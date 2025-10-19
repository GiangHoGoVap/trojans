"""
OR-Tools CP-SAT solver for ITC-2007 Track 3 timetabling.
Usage: python main.py <input_file> <output_file> [--time_limit 60] [--verbose]
"""

import argparse
from ortools.sat.python import cp_model
from header.faculty import Faculty
import random
import math
import time

class TimetablingSolver:
    def __init__(self, faculty: Faculty):
        self.faculty = faculty
        self._build_events()
        self._build_feasible_pairs()
        
    def _build_events(self):
        """Build event list: one event per lecture of each course"""
        self.events = []
        for c in range(self.faculty.Courses()):
            n_lect = self.faculty.CourseVector(c).lectures
            for li in range(n_lect):
                self.events.append((len(self.events), c, li))
        
        self.course_events = {c: [] for c in range(self.faculty.Courses())}
        for eid, c, li in self.events:
            self.course_events[c].append(eid)
    
    def _build_feasible_pairs(self):
        """Create decision variables for feasible assignments"""
        self.feasible_pairs = {}
        
        for eid, c, li in self.events:
            pairs = []
            for p in range(self.faculty.Periods()):
                if not self.faculty.Available(c, p):
                    continue
                for r in range(1, self.faculty.Rooms() + 1):
                    pairs.append((p, r))
            
            if not pairs:
                pairs = [(p, r) for p in range(self.faculty.Periods()) for r in range(1, self.faculty.Rooms() + 1)]
            
            self.feasible_pairs[eid] = pairs
    
    def _add_hard_constraints(self, model, x):
        """Add hard constraints"""
        # Each event assigned to exactly one (period, room)
        for eid, _, _ in self.events:
            model.Add(sum(x[(eid, p, r)] for p, r in self.feasible_pairs[eid]) == 1)
        
        # No two events in same room & period
        for p in range(self.faculty.Periods()):
            for r in range(1, self.faculty.Rooms() + 1):
                terms = [x[(eid, p, r)] for eid, _, _ in self.events if (eid, p, r) in x]
                if terms:
                    model.Add(sum(terms) <= 1)
        
        # Course cannot have two lectures in same period
        for c in range(self.faculty.Courses()):
            for p in range(self.faculty.Periods()):
                terms = []
                for eid in self.course_events[c]:
                    for r in range(1, self.faculty.Rooms() + 1):
                        if (eid, p, r) in x:
                            terms.append(x[(eid, p, r)])
                if terms:
                    model.Add(sum(terms) <= 1)
        
        # Handle conflicts (curriculum + teacher)
        for c1 in range(self.faculty.Courses()):
            for c2 in range(c1 + 1, self.faculty.Courses()):
                if self.faculty.Conflict(c1, c2):
                    for p in range(self.faculty.Periods()):
                        terms = []
                        for eid in self.course_events[c1] + self.course_events[c2]:
                            for r in range(1, self.faculty.Rooms() + 1):
                                if (eid, p, r) in x:
                                    terms.append(x[(eid, p, r)])
                        if terms:
                            model.Add(sum(terms) <= 1)
    
    def _add_soft_constraints(self, model, x):
        """Add soft constraints and build objective"""
        objective_terms = []
        
        self._add_room_capacity_penalty(objective_terms, model, x)
        self._add_min_working_days_penalty(objective_terms, model, x)
        self._add_curriculum_compactness_penalty(objective_terms, model, x)
        self._add_room_stability_penalty(objective_terms, model, x)
        
        model.Minimize(sum(w * var for w, var in objective_terms))
    
    def _add_room_capacity_penalty(self, objective_terms, model, x):
        """Room capacity overflow penalty"""
        for eid, c, li in self.events:
            students = self.faculty.CourseVector(c).students
            for p, r in self.feasible_pairs[eid]:
                cap = self.faculty.RoomVector(r).capacity
                overflow = max(0, students - cap)
                if overflow > 0:
                    objective_terms.append((overflow, x[(eid, p, r)]))
    
    def _add_min_working_days_penalty(self, objective_terms, model, x):
        """Minimum working days penalty"""
        periods_per_day = self.faculty.PeriodsPerDay()
        n_days = self.faculty.Days()
        
        # y[c,d] = 1 if course c has any lecture in day d
        y = {}
        for c in range(self.faculty.Courses()):
            for d in range(n_days):
                y[(c, d)] = model.NewBoolVar(f"y_c{c}_d{d}")
                
                day_terms = []
                for eid in self.course_events[c]:
                    for p in range(d * periods_per_day, (d + 1) * periods_per_day):
                        for r in range(1, self.faculty.Rooms() + 1):
                            if (eid, p, r) in x:
                                day_terms.append(x[(eid, p, r)])
                
                if day_terms:
                    model.AddMaxEquality(y[(c, d)], day_terms)
                else:
                    model.Add(y[(c, d)] == 0)
        
        # Slack for missing working days
        for c in range(self.faculty.Courses()):
            min_days = self.faculty.CourseVector(c).min_working_days
            sum_y = sum(y[(c, d)] for d in range(n_days))
            s_minwork = model.NewIntVar(0, min_days, f"s_minwork_c{c}")
            model.Add(s_minwork >= min_days - sum_y)
            objective_terms.append((self.faculty.MIN_WORKING_DAYS_COST, s_minwork))
    
    def _add_curriculum_compactness_penalty(self, objective_terms, model, x):
        """Curriculum compactness penalty"""
        periods_per_day = self.faculty.PeriodsPerDay()
        
        # u[g,p] = 1 if curriculum g has any lecture at period p
        u = {}
        for g in range(self.faculty.Curricula()):
            for p in range(self.faculty.Periods()):
                u[(g, p)] = model.NewBoolVar(f"u_g{g}_p{p}")
                
                terms = []
                for eid, c, li in self.events:
                    if self.faculty.curriculum_member(c, g):
                        for r in range(1, self.faculty.Rooms() + 1):
                            if (eid, p, r) in x:
                                terms.append(x[(eid, p, r)])
                
                if terms:
                    model.AddMaxEquality(u[(g, p)], terms)
                else:
                    model.Add(u[(g, p)] == 0)
        
        # iso[g,p] = 1 if period p is isolated (no neighbors in same day)
        for g in range(self.faculty.Curricula()):
            for p in range(self.faculty.Periods()):
                day = p // periods_per_day
                day_start = day * periods_per_day
                day_end = day_start + periods_per_day - 1
                
                iso = model.NewBoolVar(f"iso_g{g}_p{p}")
                model.Add(iso <= u[(g, p)])
                
                neighbors = []
                if p > day_start:
                    neighbors.append(u[(g, p - 1)])
                    model.Add(iso <= 1 - u[(g, p - 1)])
                if p < day_end:
                    neighbors.append(u[(g, p + 1)])
                    model.Add(iso <= 1 - u[(g, p + 1)])
                
                if neighbors:
                    model.Add(iso + sum(neighbors) >= u[(g, p)])
                else:
                    model.Add(iso == u[(g, p)])
                
                objective_terms.append((self.faculty.CURRICULUM_COMPACTNESS_COST, iso))
    
    def _add_room_stability_penalty(self, objective_terms, model, x):
        """Room stability penalty"""
        # z[c,r] = 1 if course c uses room r
        for c in range(self.faculty.Courses()):
            room_usage = []
            for r in range(1, self.faculty.Rooms() + 1):
                z = model.NewBoolVar(f"z_c{c}_r{r}")
                
                terms = []
                for eid in self.course_events[c]:
                    for p in range(self.faculty.Periods()):
                        if (eid, p, r) in x:
                            terms.append(x[(eid, p, r)])
                
                if terms:
                    model.AddMaxEquality(z, terms)
                else:
                    model.Add(z == 0)
                
                room_usage.append(z)
            
            # Penalty for using more than one room
            s_room = model.NewIntVar(0, self.faculty.Rooms(), f"s_room_c{c}")
            model.Add(s_room >= sum(room_usage) - 1)
            objective_terms.append((self.faculty.ROOM_STABILITY_COST, s_room))
    
    def build_model(self, fixed_assignments=None):
        model = cp_model.CpModel()
        x = {}
        for eid, pairs in self.feasible_pairs.items():
            for p, r in pairs:
                x[(eid, p, r)] = model.NewBoolVar(f"x_e{eid}_p{p}_r{r}")

        if fixed_assignments:
            for eid, (p, r) in fixed_assignments.items():
                if (eid, p, r) in x:
                    model.Add(x[(eid, p, r)] == 1)

        self._add_hard_constraints(model, x)
        self._add_soft_constraints(model, x)
        return model, x

    def solve(self, time_limit_sec: int = 60, verbose: bool = False):
        """Solve the model and return assignments"""
        model, x = self.build_model()
        
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit_sec
        solver.parameters.num_search_workers = 8
        if verbose:
            solver.parameters.log_search_progress = True

        result = solver.Solve(model)
        
        if result in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            assignments = self._extract_assignments(solver, x)
            return assignments, solver, result
        else:
            print(f"No solution found (status: {solver.StatusName(result)})")
            return None, solver, result

    def _extract_assignments(self, solver, x):
        """Extract assignments from solved model"""
        assignments = []
        for eid, c, li in self.events:
            found = False
            for p, r in self.feasible_pairs[eid]:
                if solver.Value(x[(eid, p, r)]) == 1:
                    assignments.append((eid, c, li, p, r))
                    found = True
                    break
            if not found:
                assignments.append((eid, c, li, -1, -1))
        return assignments

def write_solution_file(assignments, faculty: Faculty, out_path: str):
    """Write solution to file"""
    with open(out_path, "w", encoding="utf-8") as f:
        for eid, c, li, p, r in sorted(assignments, key=lambda t: (t[1], t[3], t[4])):
            if p < 0 or r < 1:
                continue
            day = p // faculty.PeriodsPerDay()
            day_period = p % faculty.PeriodsPerDay()
            f.write(f"{faculty.CourseVector(c).name} {faculty.RoomVector(r).name} {day} {day_period}\n")
    print(f"Solution written to {out_path}")

def main():
    parser = argparse.ArgumentParser(description="OR-Tools CP-SAT timetabling solver")
    parser.add_argument("input_file", help="Faculty input file (ITC format)")
    parser.add_argument("output_file", help="Output solution file")
    parser.add_argument("--time_limit", type=int, default=60, help="Time limit in seconds")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose output")
    args = parser.parse_args()

    faculty = Faculty(args.input_file)
    solver = TimetablingSolver(faculty)
    assignments, cp_solver, status = solver.solve(args.time_limit, args.verbose)
    
    if assignments:
        write_solution_file(assignments, faculty, args.output_file)

if __name__ == "__main__":
    main()