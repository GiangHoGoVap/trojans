import argparse
import time
import random
from copy import deepcopy

from header.faculty import Faculty
from vnd_pgp.evaluation import evaluate_solution
from vnd_pgp.neighborhoods import intensify_vnd_once
from vnd_pgp.pgp import penalty_guided_perturbation
from vnd_pgp.cp_sat import CPSATSolver

def run_solver(faculty, time_limit=1800, vnd_time=60, eta_min=4, eta_max=20, q=30, phi=4.0, verbose=False):
    """
    Main metaheuristic loop combining:
      - Initialization (feasible sol by OR-Tools)
      - Intensification (Variable Neighborhood Descent: N1 <--> N2)
      - Diversification (Penalty-Guided Perturbation, adaptive strength)
    """

    # ---- Phase 1: Initialization via OR-Tools ----
    solver = CPSATSolver(faculty)
    init_assignments, cp_solver, status = solver.solve(time_limit_sec=300, verbose=False)
    if not init_assignments:
        raise RuntimeError("OR-Tools failed to find feasible initial solution")

    events = solver.events
    feasible_pairs = solver.feasible_pairs
    assign = {eid: (p, r) for eid, c, li, p, r in init_assignments if p >= 0 and r >= 1}

    best_assign = deepcopy(assign)
    best_cost, _ = evaluate_solution(faculty, events, best_assign)

    if verbose:
        print(f"[INIT] Feasible initial solution with cost = {best_cost}")

    # ---- Phase 2: Intensification (VND loop) ----
    cur_assign, cur_cost = intensify_vnd_once(faculty, events, feasible_pairs, assign, vnd_time=vnd_time, verbose=verbose)
    if cur_cost < best_cost:
        best_cost, best_assign = cur_cost, deepcopy(cur_assign)
        if verbose:
            print(f"[GLOBAL] Improved after first VND: {best_cost}")

    # ---- Phase 3: Iterative Diversification (PGP + Intensify) ----
    start_time = time.time()
    perturb_count = 0
    stagnation = 0
    eta = eta_min

    while time.time() - start_time < time_limit:
        perturb_count += 1

        # Penalty-guided perturbation (always on best solution so far)
        perturbed_assign, perturbed_cost = penalty_guided_perturbation(faculty, events, feasible_pairs, best_assign, best_cost, q=q, eta=eta, phi=phi, verbose=verbose)

        # Local intensification (short VND)
        local_assign, local_cost = intensify_vnd_once(faculty, events, feasible_pairs, perturbed_assign, vnd_time=vnd_time, verbose=verbose)

        # Acceptance rule: strong exploitation (accept only if improved)
        if local_cost < best_cost:
            best_assign = deepcopy(local_assign)
            best_cost = local_cost
            stagnation = 0
            eta = eta_min  # reset perturb strength
            if verbose:
                print(f"[GLOBAL] New best solution found: {best_cost} (perturb #{perturb_count})")
        else:
            stagnation += 1
            if stagnation > 5:
                eta = min(eta + 2, eta_max)
                if verbose:
                    print(f"[PGP] Increasing perturbation strength η → {eta}")

        # Optional occasional diversification (accept slightly worse)
        if random.random() < 0.02 and local_cost < best_cost * 1.02:
            if verbose:
                print(f"[ACCEPT] Slightly worse solution accepted ({local_cost:.2f} > {best_cost:.2f})")
            best_assign, best_cost = deepcopy(local_assign), local_cost

        # Stopping conditions
        if best_cost == 0:
            if verbose:
                print("[TERMINATE] Zero-cost solution found.")
            break
        if perturb_count > 200:
            if verbose:
                print("[TERMINATE] Reached max perturbation cycles.")
            break

    if verbose:
        print(f"[END] Best cost={best_cost} after {perturb_count} perturbations "
              f"({time.time() - start_time:.1f}s elapsed)")

    return best_assign, best_cost, events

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
    parser = argparse.ArgumentParser(description="CP-SAT + VND Intensification + Penalty-Guided Perturbation (ITC-2007 Track 3)")
    parser.add_argument("input_file", help="ITC input file")
    parser.add_argument("output_file", help="Output .sol file")
    parser.add_argument("--time_limit", type=int, default=1800, help="Global time limit (seconds)")
    parser.add_argument("--vnd_time", type=int, default=60, help="Seconds per VND intensification phase")
    parser.add_argument("--eta_min", type=int, default=4, help="Minimum perturbation strength η_min")
    parser.add_argument("--eta_max", type=int, default=20, help="Maximum perturbation strength η_max")
    parser.add_argument("--q", type=int, default=30, help="Number of top penalized lectures to consider (q)")
    parser.add_argument("--phi", type=float, default=4.0, help="Exponent φ for selection probability P(k) ∝ k^-φ")
    parser.add_argument("--verbose", action="store_true", help="Enable detailed logs")
    args = parser.parse_args()

    faculty = Faculty(args.input_file)

    best_assign, best_cost, events = run_solver(faculty=faculty, time_limit=args.time_limit, vnd_time=args.vnd_time, eta_min=args.eta_min, eta_max=args.eta_max, q=args.q, phi=args.phi, verbose=args.verbose)

    # Convert assign dict -> output tuples (eid, course, lecture, period, room)
    out_tuples = []
    for eid, (p, r) in best_assign.items():
        c, li = events[eid][1], events[eid][2]
        out_tuples.append((eid, c, li, p, r))

    write_solution_file(out_tuples, faculty, args.output_file)
    print(f"[MAIN] Finished. Best cost = {best_cost}")

if __name__ == "__main__":
    main()
