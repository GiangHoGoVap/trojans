from __future__ import annotations

from ortools.sat.python import cp_model

from header.track2_instance import DAYS, END_OF_DAY_SLOTS, SLOTS_PER_DAY, SLOTS_PER_WEEK, Track2Instance


class CPSATTrack2Solver:
    def __init__(self, instance: Track2Instance):
        self.instance = instance
        self.feasible_pairs: dict[int, list[tuple[int, int]]] = {
            e: instance.feasible_pairs_for_event(e) for e in range(instance.noevents)
        }

    def build_model(self, allow_unplaced: bool = False):
        model = cp_model.CpModel()
        x: dict[tuple[int, int, int], cp_model.IntVar] = {}

        for e in range(self.instance.noevents):
            for slot, room in self.feasible_pairs[e]:
                x[(e, slot, room)] = model.NewBoolVar(f"x_e{e}_p{slot}_r{room}")

        unplaced = {}
        if allow_unplaced:
            for e in range(self.instance.noevents):
                unplaced[e] = model.NewBoolVar(f"unplaced_e{e}")

        # Each event assigned once (or marked unplaced).
        for e in range(self.instance.noevents):
            terms = [x[(e, slot, room)] for slot, room in self.feasible_pairs[e]]
            if allow_unplaced:
                model.Add(sum(terms) + unplaced[e] == 1)
            else:
                model.Add(sum(terms) == 1)

        # Room occupation: at most one event per (slot, room).
        for slot in range(SLOTS_PER_WEEK):
            for room in range(self.instance.norooms):
                terms = [
                    x[(e, slot, room)]
                    for e in range(self.instance.noevents)
                    if (e, slot, room) in x
                ]
                if terms:
                    model.Add(sum(terms) <= 1)

        # Student clashes: each student attends at most one event per slot.
        for s in range(self.instance.nostudents):
            for slot in range(SLOTS_PER_WEEK):
                terms = []
                for e in self.instance.events_of_student[s]:
                    for room in range(self.instance.norooms):
                        if (e, slot, room) in x:
                            terms.append(x[(e, slot, room)])
                if terms:
                    model.Add(sum(terms) <= 1)

        # Precedence: event a must be after event b.
        event_slot: dict[int, cp_model.IntVar] = {}
        for e in range(self.instance.noevents):
            event_slot[e] = model.NewIntVar(0, SLOTS_PER_WEEK - 1, f"slot_e{e}")
            model.Add(
                event_slot[e]
                == sum(slot * x[(e, slot, room)] for slot, room in self.feasible_pairs[e])
            )

        for a in range(self.instance.noevents):
            for b in self.instance.predecessors[a]:
                if allow_unplaced:
                    # Relax precedence when either event is unplaced.
                    model.Add(event_slot[a] >= event_slot[b] + 1).OnlyEnforceIf(
                        [unplaced[a].Not(), unplaced[b].Not()]
                    )
                else:
                    model.Add(event_slot[a] >= event_slot[b] + 1)

        # Soft costs.
        objective_terms: list[cp_model.LinearExpr] = []

        # u[s,slot] occupied indicators (because clashes are hard, this is 0/1).
        u: dict[tuple[int, int], cp_model.IntVar] = {}
        for s in range(self.instance.nostudents):
            for slot in range(SLOTS_PER_WEEK):
                v = model.NewBoolVar(f"u_s{s}_p{slot}")
                u[(s, slot)] = v
                terms = []
                for e in self.instance.events_of_student[s]:
                    for room in range(self.instance.norooms):
                        if (e, slot, room) in x:
                            terms.append(x[(e, slot, room)])
                if terms:
                    # Since sum(terms)<=1, equality makes v exact occupancy.
                    model.Add(v == sum(terms))
                else:
                    model.Add(v == 0)

        # End-of-day penalty.
        objective_terms.extend(u[(s, slot)] for s in range(self.instance.nostudents) for slot in END_OF_DAY_SLOTS)

        # Single event per day penalty.
        for s in range(self.instance.nostudents):
            for d in range(DAYS):
                slots = [d * SLOTS_PER_DAY + t for t in range(SLOTS_PER_DAY)]
                load = model.NewIntVar(0, SLOTS_PER_DAY, f"dayload_s{s}_d{d}")
                model.Add(load == sum(u[(s, slot)] for slot in slots))
                single = model.NewBoolVar(f"single_s{s}_d{d}")
                model.Add(load == 1).OnlyEnforceIf(single)
                model.Add(load != 1).OnlyEnforceIf(single.Not())
                objective_terms.append(single)

        # Three-or-more-in-a-row penalty as count of occupied triples ending at slot t.
        for s in range(self.instance.nostudents):
            for d in range(DAYS):
                base = d * SLOTS_PER_DAY
                for t in range(base + 2, base + SLOTS_PER_DAY):
                    w = model.NewBoolVar(f"triple_s{s}_p{t}")
                    model.Add(w <= u[(s, t)])
                    model.Add(w <= u[(s, t - 1)])
                    model.Add(w <= u[(s, t - 2)])
                    model.Add(w >= u[(s, t)] + u[(s, t - 1)] + u[(s, t - 2)] - 2)
                    objective_terms.append(w)

        if allow_unplaced:
            # Track 2 distance-to-feasibility is the number of students on unplaced events.
            objective_terms.extend(
                10000 * len(self.instance.students_of_event[e]) * unplaced[e]
                for e in range(self.instance.noevents)
            )

        model.Minimize(sum(objective_terms))
        return model, x

    def solve(self, time_limit_sec: int = 120, allow_unplaced: bool = False, verbose: bool = False):
        model, x = self.build_model(allow_unplaced=allow_unplaced)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit_sec
        solver.parameters.num_search_workers = 8
        if verbose:
            solver.parameters.log_search_progress = True

        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None, solver, status

        assign: dict[int, tuple[int, int]] = {}
        for e in range(self.instance.noevents):
            found = False
            for slot, room in self.feasible_pairs[e]:
                if solver.Value(x[(e, slot, room)]) == 1:
                    assign[e] = (slot, room)
                    found = True
                    break
            if not found:
                assign[e] = (-1, -1)

        return assign, solver, status
