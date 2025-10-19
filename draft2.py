"""
OR-Tools CP-SAT solver for ITC-2007 Track 3 timetabling with Advanced LNS.
Usage: python main.py <input_file> <output_file> [--time_limit 300] [--lns_iterations 20] [--verbose]
"""

import argparse
from ortools.sat.python import cp_model
from header.faculty import Faculty
import random
from collections import defaultdict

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

    def _build_violation_cache(self, assignments):
        """Build cached structures for incremental violation calculation"""
        assignment_dict = {eid: (p, r) for eid, c, li, p, r in assignments}
        periods_per_day = self.faculty.PeriodsPerDay()
        
        # Cache curriculum period lecture counts
        curriculum_period_lectures = {}
        for g in range(self.faculty.Curricula()):
            for p in range(self.faculty.Periods()):
                count = 0
                for eid, c, li in self.events:
                    if self.faculty.curriculum_member(c, g):
                        assigned_p, _ = assignment_dict.get(eid, (-1, -1))
                        if assigned_p == p:
                            count += 1
                curriculum_period_lectures[(g, p)] = count
        
        # Cache course day usage
        course_days = {}
        for c in range(self.faculty.Courses()):
            days_used = set()
            for eid in self.course_events[c]:
                p, r = assignment_dict.get(eid, (-1, -1))
                if p >= 0:
                    days_used.add(p // periods_per_day)
            course_days[c] = days_used
        
        # Cache course room usage
        course_rooms = {}
        for c in range(self.faculty.Courses()):
            rooms_used = set()
            for eid in self.course_events[c]:
                p, r = assignment_dict.get(eid, (-1, -1))
                if r >= 1:
                    rooms_used.add(r)
            course_rooms[c] = rooms_used
        
        return {
            'assignment_dict': assignment_dict,
            'curriculum_period_lectures': curriculum_period_lectures,
            'course_days': course_days,
            'course_rooms': course_rooms,
            'periods_per_day': periods_per_day
        }
    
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

    def calculate_violations(self, assignments, cache=None):
        """Calculate constraint violations matching the official validator"""
        violations = defaultdict(lambda: {'total': 0, 'types': defaultdict(int)})
        
        # Build or use cached structures
        if cache is None:
            cache = self._build_violation_cache(assignments)
        
        assignment_dict = cache['assignment_dict']
        curriculum_period_lectures = cache['curriculum_period_lectures']
        course_days = cache['course_days']
        course_rooms = cache['course_rooms']
        periods_per_day = cache['periods_per_day']
        
        # Room capacity violations (direct cost, not multiplied)
        for eid, c, li, p, r in assignments:
            if p < 0 or r < 1:
                continue
            students = self.faculty.CourseVector(c).students
            cap = self.faculty.RoomVector(r).capacity
            overflow = max(0, students - cap)
            if overflow > 0:
                violations[eid]['total'] += overflow
                violations[eid]['types']['room_capacity'] += overflow
        
        # Min working days violations (multiplied by cost)
        for c in range(self.faculty.Courses()):
            days_used = course_days[c]
            min_days = self.faculty.CourseVector(c).min_working_days
            shortfall = max(0, min_days - len(days_used))
            if shortfall > 0:
                cost_per_event = (shortfall * self.faculty.MIN_WORKING_DAYS_COST) / len(self.course_events[c])
                for eid in self.course_events[c]:
                    violations[eid]['total'] += cost_per_event
                    violations[eid]['types']['min_working_days'] += cost_per_event
        
        # Curriculum compactness violations (matching validator logic exactly)
        for g in range(self.faculty.Curricula()):
            for p in range(self.faculty.Periods()):
                lectures_at_p = curriculum_period_lectures.get((g, p), 0)
                
                if lectures_at_p > 0:
                    # Get left and right neighbors
                    left = curriculum_period_lectures.get((g, p - 1), 0) if p > 0 else 0
                    right = curriculum_period_lectures.get((g, p + 1), 0) if p < self.faculty.Periods() - 1 else 0
                    
                    is_isolated = False
                    
                    # Check if isolated according to validator rules
                    if p % periods_per_day == 0 and right == 0:
                        # First period of day with no right neighbor
                        is_isolated = True
                    elif p % periods_per_day == periods_per_day - 1 and left == 0:
                        # Last period of day with no left neighbor
                        is_isolated = True
                    elif left == 0 and right == 0:
                        # Middle period with no neighbors
                        is_isolated = True
                    
                    if is_isolated:
                        # Find events at this period for this curriculum
                        events_at_p = []
                        for eid, c, li in self.events:
                            if self.faculty.curriculum_member(c, g):
                                assigned_p, _ = assignment_dict.get(eid, (-1, -1))
                                if assigned_p == p:
                                    events_at_p.append(eid)
                        
                        # Each lecture in isolated period counts (multiplied by lectures_at_p)
                        cost_per_event = (lectures_at_p * self.faculty.CURRICULUM_COMPACTNESS_COST) / len(events_at_p) if events_at_p else 0
                        for eid in events_at_p:
                            violations[eid]['total'] += cost_per_event
                            violations[eid]['types']['compactness'] += cost_per_event
        
        # Room stability violations (multiplied by cost)
        for c in range(self.faculty.Courses()):
            rooms_used = course_rooms[c]
            extra_rooms = max(0, len(rooms_used) - 1)
            if extra_rooms > 0:
                cost_per_event = (extra_rooms * self.faculty.ROOM_STABILITY_COST) / len(self.course_events[c])
                for eid in self.course_events[c]:
                    violations[eid]['total'] += cost_per_event
                    violations[eid]['types']['room_stability'] += cost_per_event
        
        return violations

    def calculate_violations_incremental(self, old_assignments, new_assignments, old_violations, old_cache):
        """Incrementally update violations based on changed events only"""
        # Find changed events
        old_dict = {eid: (p, r) for eid, c, li, p, r in old_assignments}
        new_dict = {eid: (p, r) for eid, c, li, p, r in new_assignments}
        
        changed_events = set()
        for eid in old_dict:
            if old_dict[eid] != new_dict.get(eid, (-1, -1)):
                changed_events.add(eid)
        
        # If too many changes, just recalculate everything
        if len(changed_events) > len(self.events) * 0.3:
            return self.calculate_violations(new_assignments)
        
        # Get affected courses and curricula
        affected_courses = set()
        affected_periods = set()
        affected_curricula = set()
        
        for eid in changed_events:
            _, c, _ = self.events[eid]
            affected_courses.add(c)
            old_p, old_r = old_dict.get(eid, (-1, -1))
            new_p, new_r = new_dict.get(eid, (-1, -1))
            if old_p >= 0:
                affected_periods.add(old_p)
            if new_p >= 0:
                affected_periods.add(new_p)
            
            # Add curricula for this course
            for g in range(self.faculty.Curricula()):
                if self.faculty.curriculum_member(c, g):
                    affected_curricula.add(g)
        
        # Add neighboring periods for compactness
        periods_to_check = set()
        for p in affected_periods:
            periods_to_check.add(p)
            if p > 0:
                periods_to_check.add(p - 1)
            if p < self.faculty.Periods() - 1:
                periods_to_check.add(p + 1)
        
        # Start with old violations and update incrementally
        violations = defaultdict(lambda: {'total': 0, 'types': defaultdict(int)})
        for eid, v in old_violations.items():
            violations[eid]['total'] = v['total']
            violations[eid]['types'] = defaultdict(int, v['types'])
        
        # Update cache incrementally
        new_cache = {
            'assignment_dict': new_dict,
            'curriculum_period_lectures': dict(old_cache['curriculum_period_lectures']),
            'course_days': {c: set(days) for c, days in old_cache['course_days'].items()},
            'course_rooms': {c: set(rooms) for c, rooms in old_cache['course_rooms'].items()},
            'periods_per_day': old_cache['periods_per_day']
        }
        
        periods_per_day = new_cache['periods_per_day']
        
        # Update curriculum period counts for affected periods
        for g in affected_curricula:
            for p in periods_to_check:
                count = 0
                for eid, c, li in self.events:
                    if self.faculty.curriculum_member(c, g):
                        assigned_p, _ = new_dict.get(eid, (-1, -1))
                        if assigned_p == p:
                            count += 1
                new_cache['curriculum_period_lectures'][(g, p)] = count
        
        # Update course days and rooms for affected courses
        for c in affected_courses:
            days_used = set()
            rooms_used = set()
            for eid in self.course_events[c]:
                p, r = new_dict.get(eid, (-1, -1))
                if p >= 0:
                    days_used.add(p // periods_per_day)
                if r >= 1:
                    rooms_used.add(r)
            new_cache['course_days'][c] = days_used
            new_cache['course_rooms'][c] = rooms_used
        
        # Clear violations for affected events and courses
        events_to_recalc = set(changed_events)
        for c in affected_courses:
            events_to_recalc.update(self.course_events[c])
        
        for eid in events_to_recalc:
            violations[eid]['total'] = 0
            violations[eid]['types'] = defaultdict(int)
        
        # Recalculate room capacity for changed events only
        for eid in changed_events:
            _, c, li = self.events[eid]
            p, r = new_dict.get(eid, (-1, -1))
            if p >= 0 and r >= 1:
                students = self.faculty.CourseVector(c).students
                cap = self.faculty.RoomVector(r).capacity
                overflow = max(0, students - cap)
                if overflow > 0:
                    violations[eid]['total'] += overflow
                    violations[eid]['types']['room_capacity'] += overflow
        
        # Recalculate min working days for affected courses
        for c in affected_courses:
            days_used = new_cache['course_days'][c]
            min_days = self.faculty.CourseVector(c).min_working_days
            shortfall = max(0, min_days - len(days_used))
            if shortfall > 0:
                cost_per_event = (shortfall * self.faculty.MIN_WORKING_DAYS_COST) / len(self.course_events[c])
                for eid in self.course_events[c]:
                    violations[eid]['total'] += cost_per_event
                    violations[eid]['types']['min_working_days'] += cost_per_event
        
        # Recalculate compactness for affected curricula and periods
        for g in affected_curricula:
            for p in periods_to_check:
                lectures_at_p = new_cache['curriculum_period_lectures'].get((g, p), 0)
                
                if lectures_at_p > 0:
                    left = new_cache['curriculum_period_lectures'].get((g, p - 1), 0) if p > 0 else 0
                    right = new_cache['curriculum_period_lectures'].get((g, p + 1), 0) if p < self.faculty.Periods() - 1 else 0
                    
                    is_isolated = False
                    if p % periods_per_day == 0 and right == 0:
                        is_isolated = True
                    elif p % periods_per_day == periods_per_day - 1 and left == 0:
                        is_isolated = True
                    elif left == 0 and right == 0:
                        is_isolated = True
                    
                    if is_isolated:
                        events_at_p = []
                        for eid, c, li in self.events:
                            if self.faculty.curriculum_member(c, g):
                                assigned_p, _ = new_dict.get(eid, (-1, -1))
                                if assigned_p == p:
                                    events_at_p.append(eid)
                        
                        cost_per_event = (lectures_at_p * self.faculty.CURRICULUM_COMPACTNESS_COST) / len(events_at_p) if events_at_p else 0
                        for eid in events_at_p:
                            violations[eid]['total'] += cost_per_event
                            violations[eid]['types']['compactness'] += cost_per_event
        
        # Recalculate room stability for affected courses
        for c in affected_courses:
            rooms_used = new_cache['course_rooms'][c]
            extra_rooms = max(0, len(rooms_used) - 1)
            if extra_rooms > 0:
                cost_per_event = (extra_rooms * self.faculty.ROOM_STABILITY_COST) / len(self.course_events[c])
                for eid in self.course_events[c]:
                    violations[eid]['total'] += cost_per_event
                    violations[eid]['types']['room_stability'] += cost_per_event
        
        return violations, new_cache

    def get_related_events(self, event_ids, assignments):
        """Get events related to given events (same course, conflicting courses, same curricula)"""
        related = set(event_ids)
        assignment_dict = {eid: (p, r) for eid, c, li, p, r in assignments}
        
        # Add events from same courses
        courses = set()
        for eid in event_ids:
            _, c, _ = self.events[eid]
            courses.add(c)
        
        for c in courses:
            related.update(self.course_events[c])
        
        # Add events from conflicting courses
        for c in courses:
            for c2 in range(self.faculty.Courses()):
                if self.faculty.Conflict(c, c2):
                    related.update(self.course_events[c2])
        
        # Add events from same curricula at nearby periods
        for eid in list(related):
            p, r = assignment_dict.get(eid, (-1, -1))
            if p < 0:
                continue
            _, c, _ = self.events[eid]
            
            for g in range(self.faculty.Curricula()):
                if self.faculty.curriculum_member(c, g):
                    # Add events in same curriculum in adjacent periods
                    for other_eid, other_c, _ in self.events:
                        if self.faculty.curriculum_member(other_c, g):
                            other_p, _ = assignment_dict.get(other_eid, (-1, -1))
                            if other_p >= 0 and abs(other_p - p) <= 2:
                                related.add(other_eid)
        
        return list(related)

    def get_neighborhood_events(self, assignments, violations, neighborhood_type, size_ratio=0.2, temperature=1.0):
        """Get events to unfix based on neighborhood type"""
        assignment_dict = {eid: (p, r) for eid, c, li, p, r in assignments}
        
        if neighborhood_type == 'most_violated':
            # Select events with highest violations
            sorted_events = sorted(violations.items(), key=lambda x: x[1]['total'], reverse=True)
            n_destroy = max(1, int(len(self.events) * size_ratio))
            core_events = [eid for eid, _ in sorted_events[:n_destroy]]
            # Add related events for deeper search
            return self.get_related_events(core_events[:max(1, n_destroy//3)], assignments)[:n_destroy]
        
        elif neighborhood_type == 'strategic_swap':
            # Find pairs of events that could benefit from swapping
            events_to_swap = []
            sorted_events = sorted(violations.items(), key=lambda x: x[1]['total'], reverse=True)
            
            for eid1, v1 in sorted_events[:20]:
                p1, r1 = assignment_dict.get(eid1, (-1, -1))
                if p1 < 0:
                    continue
                
                # Find events that might improve if swapped
                for eid2, v2 in sorted_events[10:40]:
                    if eid1 == eid2:
                        continue
                    p2, r2 = assignment_dict.get(eid2, (-1, -1))
                    if p2 < 0:
                        continue
                    
                    # Check if swap makes sense (different violations)
                    if v1['types'] != v2['types']:
                        events_to_swap.extend([eid1, eid2])
                        if len(events_to_swap) >= int(len(self.events) * size_ratio):
                            break
                if len(events_to_swap) >= int(len(self.events) * size_ratio):
                    break
            
            return list(set(events_to_swap))[:int(len(self.events) * size_ratio)]
        
        elif neighborhood_type == 'room_capacity':
            # Focus on room capacity violations
            events_with_violation = [(eid, v['types']['room_capacity']) 
                                     for eid, v in violations.items() 
                                     if v['types']['room_capacity'] > 0]
            events_with_violation.sort(key=lambda x: x[1], reverse=True)
            n_destroy = max(1, min(len(events_with_violation), int(len(self.events) * size_ratio)))
            return [eid for eid, _ in events_with_violation[:n_destroy]]
        
        elif neighborhood_type == 'compactness':
            # Focus on compactness violations with context
            events_with_violation = [(eid, v['types']['compactness']) 
                                     for eid, v in violations.items() 
                                     if v['types']['compactness'] > 0]
            events_with_violation.sort(key=lambda x: x[1], reverse=True)
            n_destroy = max(1, min(len(events_with_violation), int(len(self.events) * size_ratio)))
            core_events = [eid for eid, _ in events_with_violation[:n_destroy]]
            # Add related events for better compactness restructuring
            return self.get_related_events(core_events, assignments)[:int(len(self.events) * size_ratio * 1.5)]
        
        elif neighborhood_type == 'course_cluster':
            # Select courses with violations and all related courses
            course_violations = defaultdict(int)
            for eid, v in violations.items():
                _, c, _ = self.events[eid]
                course_violations[c] += v['total']
            
            sorted_courses = sorted(course_violations.items(), key=lambda x: x[1], reverse=True)
            n_courses = max(1, int(self.faculty.Courses() * size_ratio * 0.5))
            selected_courses = set([c for c, _ in sorted_courses[:n_courses]])
            
            # Add conflicting courses
            for c in list(selected_courses):
                for c2 in range(self.faculty.Courses()):
                    if self.faculty.Conflict(c, c2):
                        selected_courses.add(c2)
                        if len(selected_courses) >= n_courses * 2:
                            break
            
            events_to_unfix = []
            for c in selected_courses:
                events_to_unfix.extend(self.course_events[c])
            return events_to_unfix[:int(len(self.events) * size_ratio)]
        
        elif neighborhood_type == 'simulated_annealing':
            # Probabilistic selection based on violations and temperature
            event_probs = []
            total_violation = sum(v['total'] for v in violations.values()) + 1
            
            for eid, v in violations.items():
                # Higher violations = higher probability, modulated by temperature
                prob = (v['total'] / total_violation) ** (1.0 / temperature)
                event_probs.append((eid, prob))
            
            # Normalize probabilities
            total_prob = sum(p for _, p in event_probs)
            event_probs = [(eid, p/total_prob) for eid, p in event_probs]
            
            # Sample events based on probabilities
            n_destroy = max(1, int(len(self.events) * size_ratio))
            selected = random.choices([eid for eid, _ in event_probs], 
                                     weights=[p for _, p in event_probs], 
                                     k=n_destroy)
            return list(set(selected))
        
        elif neighborhood_type == 'random':
            # Random destruction
            n_destroy = max(1, int(len(self.events) * size_ratio))
            return random.sample(range(len(self.events)), n_destroy)
        
        return []
    
    def apply_vnd(self, assignments, max_time_per_neighborhood=5, verbose=False, cache=None):
        """Apply Variable Neighborhood Descent to improve solution locally"""
        if verbose:
            print("\n   [VND] Starting Variable Neighborhood Descent...")
        
        # VND neighborhoods (ordered from smallest to largest)
        vnd_neighborhoods = [
            ('room_capacity', 0.05),      # Very small, focused on room issues
            ('compactness', 0.08),         # Small, focused on compactness
            ('strategic_swap', 0.10),      # Medium, smart swaps
            ('most_violated', 0.15),       # Larger, general improvement
        ]
        
        current_assignments = assignments
        if cache is None:
            current_cache = self._build_violation_cache(current_assignments)
        else:
            current_cache = cache
        current_violations = self.calculate_violations(current_assignments, current_cache)
        current_cost = sum(v['total'] for v in current_violations.values())
        
        k = 0  # Current neighborhood index
        improvements = 0
        
        while k < len(vnd_neighborhoods):
            neighborhood_name, size_ratio = vnd_neighborhoods[k]
            
            # Get events to optimize in this neighborhood
            events_to_unfix = self.get_neighborhood_events(
                current_assignments, current_violations, 
                neighborhood_name, size_ratio
            )
            
            if not events_to_unfix:
                k += 1
                continue
            
            # Fix all other events
            fixed_assignments = {}
            for eid, c, li, p, r in current_assignments:
                if eid not in events_to_unfix and p >= 0 and r >= 1:
                    fixed_assignments[eid] = (p, r)
            
            # Solve subproblem
            model, x = self.build_model(fixed_assignments)
            solver = cp_model.CpSolver()
            solver.parameters.max_time_in_seconds = max_time_per_neighborhood
            solver.parameters.num_search_workers = 4
            
            result = solver.Solve(model)
            
            if result in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                new_assignments = self._extract_assignments(solver, x)
                # Use incremental calculation
                new_violations, new_cache = self.calculate_violations_incremental(
                    current_assignments, new_assignments, current_violations, current_cache
                )
                new_cost = sum(v['total'] for v in new_violations.values())
                
                if new_cost < current_cost:
                    # Improvement found, restart from first neighborhood
                    improvement = current_cost - new_cost
                    current_assignments = new_assignments
                    current_violations = new_violations
                    current_cache = new_cache
                    current_cost = new_cost
                    improvements += 1
                    k = 0  # Restart from smallest neighborhood
                    
                    if verbose:
                        print(f"   [VND] {neighborhood_name:20s} → Improved by {improvement:.1f} (new cost: {current_cost:.1f})")
                else:
                    # No improvement, try next neighborhood
                    k += 1
            else:
                # Failed to solve, try next neighborhood
                k += 1
        
        if verbose:
            if improvements > 0:
                total_improvement = sum(v['total'] for v in self.calculate_violations(assignments).values()) - current_cost
                print(f"   [VND] Complete: {improvements} improvements, total gain: {total_improvement:.1f}")
            else:
                print(f"   [VND] Complete: No improvements found (local optimum)")
        
        return current_assignments, current_cost, current_cache

    def solve_with_lns(self, time_limit_sec=300, lns_iterations=20, verbose=False, use_vnd=True):
        """Solve with Advanced Large Neighborhood Search + VND"""
        print("=" * 70)
        print("Advanced LNS with Multi-Neighborhood & Adaptive Search" + (" + VND" if use_vnd else ""))
        print("=" * 70)
        
        # Initial solution - allocate good time
        initial_time = max(30, int(time_limit_sec * 0.25))
        print(f"\n[Phase 1] Getting initial solution (time limit: {initial_time}s)...")
        assignments, solver, status = self.solve(initial_time, verbose)
        
        if not assignments:
            print("Failed to find initial solution!")
            return None, None, status
        
        best_cache = self._build_violation_cache(assignments)
        best_violations = self.calculate_violations(assignments, best_cache)
        best_assignments = assignments
        best_cost = sum(v['total'] for v in best_violations.values())
        print(f"Initial cost: {best_cost}")

        if best_cost == 0:
            print("Optimal solution found in initial phase!")
            return best_assignments, solver, cp_model.OPTIMAL
        
        # Apply VND to initial solution
        if use_vnd:
            print("\n[VND Phase] Improving initial solution with VND...")
            best_assignments, best_cost, best_cache = self.apply_vnd(best_assignments, max_time_per_neighborhood=8, verbose=True, cache=best_cache)
            print(f"Cost after initial VND: {best_cost}")
        
        # Calculate remaining time for LNS iterations
        remaining_time = time_limit_sec - initial_time
        if use_vnd:
            remaining_time -= 30  # Account for VND time
        
        if remaining_time < 10:
            print("\nNot enough time for LNS iterations, returning current solution")
            return best_assignments, None, cp_model.OPTIMAL
        
        # Enhanced neighborhoods with weights
        neighborhoods = [
            'most_violated',      # Focus on worst violations with context
            'strategic_swap',     # Smart event swapping
            'compactness',        # Compactness with related events
            'course_cluster',     # Course clusters with conflicts
            'room_capacity',      # Room capacity focus
            'simulated_annealing', # Probabilistic diversification
            'random'              # Pure diversification
        ]
        neighborhood_weights = [5, 3, 3, 3, 2, 2, 1]  # Initial weights
        neighborhood_success = {n: 0 for n in neighborhoods}
        neighborhood_attempts = {n: 0 for n in neighborhoods}
        
        no_improvement_count = 0
        iteration_time = max(5, remaining_time // lns_iterations)
        best_iteration = 0
        temperature = 1.0  # For simulated annealing
        vnd_applications = 0
        
        print(f"\n[Phase 2] Advanced LNS iterations (max {lns_iterations}, ~{iteration_time}s each)")
        print("-" * 70)
        
        for iteration in range(lns_iterations):
            # Adaptive temperature (decreases over time)
            temperature = 1.0 - (iteration / lns_iterations) * 0.7
            
            # Select neighborhood based on success rates
            neighborhood = random.choices(neighborhoods, weights=neighborhood_weights)[0]
            neighborhood_attempts[neighborhood] += 1
            
            # Calculate violations for current best (use cached version)
            violations = self.calculate_violations(best_assignments, best_cache)
            
            # Adaptive destruction size
            base_ratio = 0.15
            if no_improvement_count < 3:
                size_ratio = base_ratio  # Small neighborhood
            elif no_improvement_count < 7:
                size_ratio = base_ratio * 2  # Medium neighborhood
            else:
                size_ratio = min(0.4, base_ratio * 4)  # Large neighborhood
            
            # Progressive intensification/diversification
            if iteration < lns_iterations * 0.3:
                # Early: small focused search
                size_ratio = min(size_ratio, 0.2)
            elif iteration > lns_iterations * 0.7 and no_improvement_count > 5:
                # Late with no improvement: aggressive diversification
                size_ratio = min(0.7, size_ratio * 1.5)
            
            events_to_unfix = self.get_neighborhood_events(best_assignments, violations, neighborhood, size_ratio, temperature)
            
            if not events_to_unfix:
                print(f"[{iteration+1:2d}/{lns_iterations}] No events to unfix ({neighborhood})")
                continue
            
            # Fix all other events
            fixed_assignments = {}
            for eid, c, li, p, r in best_assignments:
                if eid not in events_to_unfix and p >= 0 and r >= 1:
                    fixed_assignments[eid] = (p, r)
            
            # Solve subproblem
            unfix_pct = len(events_to_unfix) / len(self.events) * 100
            print(f"[{iteration+1:2d}/{lns_iterations}] Unfixing {len(events_to_unfix):3d} events "
                  f"({unfix_pct:4.1f}%, {neighborhood:20s}, temp={temperature:.2f})", end=" ")
            
            model, x = self.build_model(fixed_assignments)
            solver = cp_model.CpSolver()
            solver.parameters.max_time_in_seconds = iteration_time
            solver.parameters.num_search_workers = 8
            
            result = solver.Solve(model)
            
            if result in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                new_assignments = self._extract_assignments(solver, x)
                # Use incremental violation calculation
                new_violations, new_cache = self.calculate_violations_incremental(
                    best_assignments, new_assignments, violations, best_cache
                )
                new_cost = sum(v['total'] for v in new_violations.values())
                
                improvement = best_cost - new_cost
                
                # Accept new solution (even if slightly worse with small probability for diversification)
                accept_threshold = 0 if temperature < 0.3 else -5 * temperature
                
                if new_cost < best_cost or improvement > accept_threshold:
                    if new_cost < best_cost:
                        # Apply VND to further improve the solution
                        if use_vnd and (iteration + 1) % 5 == 0:  # Apply VND every 5 iterations
                            print(f"→ NEW: {new_cost:.1f} (↓{improvement:.1f})", end="")
                            vnd_assignments, vnd_cost, vnd_cache = self.apply_vnd(new_assignments, max_time_per_neighborhood=5, verbose=False, cache=new_cache)
                            if vnd_cost < new_cost:
                                new_assignments = vnd_assignments
                                new_cost = vnd_cost
                                new_cache = vnd_cache
                                vnd_applications += 1
                                vnd_gain = sum(v['total'] for v in new_violations.values()) - vnd_cost
                                print(f" [VND: ↓{vnd_gain:.1f}]")
                            else:
                                print()
                        
                        best_assignments = new_assignments
                        best_cost = new_cost
                        best_cache = new_cache
                        best_iteration = iteration + 1
                        no_improvement_count = 0
                        neighborhood_success[neighborhood] += 1
                        
                        if (iteration + 1) % 5 != 0 or not use_vnd:
                            print(f"→ ★ NEW BEST: {best_cost:.1f} (↓{improvement:.1f})")
                        
                        # Reward successful neighborhood
                        idx = neighborhoods.index(neighborhood)
                        neighborhood_weights[idx] = min(neighborhood_weights[idx] + 2, 10)
                    else:
                        # Accepted worse solution for diversification
                        print(f"→ ◐ ACCEPT: {new_cost:.1f} (diversify)")
                        no_improvement_count += 1
                else:
                    no_improvement_count += 1
                    print(f"→   No improv: {new_cost:.1f} (best: {best_cost:.1f})")
            else:
                no_improvement_count += 1
                print(f"→   Failed: {solver.StatusName(result)}")
            
            # Decay weights of unsuccessful neighborhoods
            if (iteration + 1) % 5 == 0:
                for i, n in enumerate(neighborhoods):
                    if neighborhood_attempts[n] > 0:
                        success_rate = neighborhood_success[n] / neighborhood_attempts[n]
                        if success_rate < 0.1 and neighborhood_weights[i] > 1:
                            neighborhood_weights[i] = max(1, neighborhood_weights[i] - 1)

            # Restart with perturbation if very stuck
            if no_improvement_count >= 15 and iteration < lns_iterations - 5:
                print(f"\n   ⚠️  STUCK! Applying large perturbation (80% destruction)...")
                perturbation_events = random.sample(range(len(self.events)), int(len(self.events) * 0.8))
                fixed_perturb = {}
                for eid, c, li, p, r in best_assignments:
                    if eid not in perturbation_events and p >= 0 and r >= 1:
                        fixed_perturb[eid] = (p, r)
                
                model_perturb, x_perturb = self.build_model(fixed_perturb)
                solver_perturb = cp_model.CpSolver()
                solver_perturb.parameters.max_time_in_seconds = iteration_time * 2
                solver_perturb.parameters.num_search_workers = 8
                
                result_perturb = solver_perturb.Solve(model_perturb)
                if result_perturb in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                    perturb_assignments = self._extract_assignments(solver_perturb, x_perturb)
                    perturb_cache = self._build_violation_cache(perturb_assignments)
                    perturb_violations = self.calculate_violations(perturb_assignments, perturb_cache)
                    perturb_cost = sum(v['total'] for v in perturb_violations.values())
                    
                    # Apply VND to perturbation if enabled
                    if use_vnd:
                        print(f"   Applying VND to perturbation...", end=" ")
                        perturb_assignments, perturb_cost, perturb_cache = self.apply_vnd(perturb_assignments, max_time_per_neighborhood=5, verbose=False, cache=perturb_cache)
                        print(f"VND cost: {perturb_cost:.1f}")
                    
                    if perturb_cost < best_cost:
                        best_assignments = perturb_assignments
                        best_cost = perturb_cost
                        best_cache = perturb_cache
                        print(f"   ✓ Perturbation succeeded: NEW BEST = {int(best_cost)}")
                        no_improvement_count = 0
                    else:
                        print(f"   ✗ Perturbation failed: {int(perturb_cost)} vs {int(best_cost)}")
                        no_improvement_count = 8  # Reset but don't go back to 0
                else:
                    print(f"   ✗ Perturbation solver failed")
                    no_improvement_count = 8
        
        # Final VND application
        if use_vnd:
            print("\n[Final VND] Applying final VND polish...")
            final_assignments, final_cost, final_cache = self.apply_vnd(best_assignments, max_time_per_neighborhood=10, verbose=True, cache=best_cache)
            if final_cost < best_cost:
                best_assignments = final_assignments
                best_cost = final_cost
                best_cache = final_cache
                print(f"Final VND improved solution to: {best_cost}")
        
        print("-" * 70)
        print(f"\n📊 Final Statistics:")
        print(f"   Best cost: {best_cost} (found at iteration {best_iteration})")
        if use_vnd:
            print(f"   VND applications: {vnd_applications}")
        print(f"   Neighborhood Success Rates:")
        for n in neighborhoods:
            if neighborhood_attempts[n] > 0:
                rate = neighborhood_success[n] / neighborhood_attempts[n] * 100
                print(f"      {n:20s}: {neighborhood_success[n]:2d}/{neighborhood_attempts[n]:2d} ({rate:5.1f}%)")
        print("=" * 70)
        
        return best_assignments, None, cp_model.OPTIMAL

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
    parser = argparse.ArgumentParser(description="OR-Tools CP-SAT timetabling solver with Advanced LNS + VND")
    parser.add_argument("input_file", help="Faculty input file (ITC format)")
    parser.add_argument("output_file", help="Output solution file")
    parser.add_argument("--time_limit", type=int, default=300, help="Total time limit in seconds (default: 300)")
    parser.add_argument("--lns_iterations", type=int, default=20, help="Number of LNS iterations (default: 20)")
    parser.add_argument("--no_lns", action="store_true", help="Disable LNS (use basic solver)")
    parser.add_argument("--no_vnd", action="store_true", help="Disable VND (use only LNS)")
    parser.add_argument("--initial_only", action="store_true", help="Stop after initial solution (no LNS)")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose output")
    args = parser.parse_args()

    faculty = Faculty(args.input_file)
    solver = TimetablingSolver(faculty)
    
    if args.no_lns or args.initial_only:
        print(f"Running basic solver (time limit: {args.time_limit}s)...")
        assignments, cp_solver, status = solver.solve(args.time_limit, args.verbose)
    else:
        use_vnd = not args.no_vnd
        assignments, cp_solver, status = solver.solve_with_lns(
            args.time_limit, 
            args.lns_iterations, 
            args.verbose,
            use_vnd=use_vnd
        )
    
    if assignments:
        write_solution_file(assignments, faculty, args.output_file)

if __name__ == "__main__":
    main()