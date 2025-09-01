#include <iostream>
#include <set>
#include <algorithm>
#include <random>
#include "header/faculty.h"

using namespace std;

struct EventAssignment {
    int course_id;
    int lecture_idx;
    int timeslot;
    int room_id;
};

struct Penalty {
    int room_capacity = 0;
    int room_stability = 0;
    int min_working_days = 0;
    int curriculum_compactness = 0;

    void reset() {
        room_capacity = 0;
        room_stability = 0;
        min_working_days = 0;
        curriculum_compactness = 0;
    }

    int total() const {
        return room_capacity + room_stability + min_working_days + curriculum_compactness;
    }

    void print() const {
        cout << "Penalties: "
             << "Room Capacity: " << room_capacity << ", "
             << "Min Working Days: " << min_working_days << ", "
             << "Curriculum Compactness: " << curriculum_compactness << ", "
             << "Room Stability: " << room_stability << endl; 
    }
};

struct Individual {
    vector<EventAssignment> chromosome;
    int fitness = INT_MAX;
    Penalty pen;

    bool operator<(const Individual& other) const {
        return fitness < other.fitness;
    }

    void printPen() const {
        pen.print();
    }
};

using Domain = vector<vector<EventAssignment>>; // domain[event_id] = list of feasible slots

bool is_feasible(const Faculty& faculty,
                 const vector<vector<bool>>& room_occupied,
                 const vector<vector<bool>>& course_scheduled,
                 const vector<vector<int>>& curriculum_count,
                 const EventAssignment& ea) {
    // Availability
    if (!faculty.Available(ea.course_id, ea.timeslot)) return false;
    // Same course twice in same period
    if (course_scheduled[ea.course_id][ea.timeslot]) return false;
    // Curriculum conflict
    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(ea.course_id, g) && curriculum_count[g][ea.timeslot] > 0) {
            return false;
        }
    }
    // Room occupied
    if (room_occupied[ea.timeslot][ea.room_id]) return false;

    return true;
}

Domain build_initial_domains(const Faculty& faculty,
                              const vector<tuple<int,int>>& event_map) {
    int total_periods = faculty.Periods();
    int total_rooms = faculty.Rooms();
    Domain domain(event_map.size());

    for (int event_id = 0; event_id < (int)event_map.size(); ++event_id) {
        auto [course_id, lecture_idx] = event_map[event_id];
        for (int period = 0; period < total_periods; ++period) {
            if (!faculty.Available(course_id, period)) continue;
            for (int room_id = 1; room_id <= total_rooms; ++room_id) {
                domain[event_id].push_back({course_id, lecture_idx, period, room_id});
            }
        }
    }
    return domain;
}

void update_tracking_structures(const EventAssignment& assign, const Faculty& faculty,
                              vector<vector<bool>>& room_occupied,
                              vector<vector<bool>>& course_scheduled,
                              vector<vector<int>>& curriculum_count) {
    room_occupied[assign.timeslot][assign.room_id] = true;
    course_scheduled[assign.course_id][assign.timeslot] = true;
    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(assign.course_id, g)) {
            curriculum_count[g][assign.timeslot]++;
        }
    }
}

void remove_from_tracking_structures(const EventAssignment& assign, const Faculty& faculty,
                                   vector<vector<bool>>& room_occupied,
                                   vector<vector<bool>>& course_scheduled,
                                   vector<vector<int>>& curriculum_count) {
    room_occupied[assign.timeslot][assign.room_id] = false;
    course_scheduled[assign.course_id][assign.timeslot] = false;
    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(assign.course_id, g)) {
            curriculum_count[g][assign.timeslot]--;
        }
    }
}

bool assign_event(
    int idx,
    Individual &ind,
    const Faculty &faculty,
    vector<vector<bool>> &room_occupied,
    vector<vector<bool>> &course_scheduled,
    vector<vector<int>> &curriculum_count
) {
    if (idx == ind.chromosome.size()) return true; // all assigned

    auto &event = ind.chromosome[idx];
    int c = event.course_id;
    int l = event.lecture_idx;

    // Gather feasible slots
    vector<pair<int, int>> feasible_slots;
    for (int period = 0; period < faculty.Periods(); ++period) {
        if (!faculty.Available(c, period)) continue;
        if (course_scheduled[c][period]) continue;

        bool curriculum_conflict = false;
        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(c, g) && curriculum_count[g][period] > 0) {
                curriculum_conflict = true;
                break;
            }
        }
        if (curriculum_conflict) continue;

        for (int room = 1; room <= faculty.Rooms(); ++room) {
            if (!room_occupied[period][room]) {
                feasible_slots.push_back({period, room});
            }
        }
    }

    // Shuffle to introduce randomness
    std::shuffle(feasible_slots.begin(), feasible_slots.end(), std::default_random_engine(rand()));

    for (auto [period, room] : feasible_slots) {
        // Assign
        event.timeslot = period;
        event.room_id = room;

        // Update trackers
        room_occupied[period][room] = true;
        course_scheduled[c][period] = true;
        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(c, g)) {
                curriculum_count[g][period]++;
            }
        }

        // Recurse to assign next lecture
        if (assign_event(idx + 1, ind, faculty, room_occupied, course_scheduled, curriculum_count)) {
            return true;
        }

        // Undo (backtrack)
        room_occupied[period][room] = false;
        course_scheduled[c][period] = false;
        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(c, g)) {
                curriculum_count[g][period]--;
            }
        }
    }

    // No slot works → backtrack further
    return false;
}

// =====================
// MRV construction with domain filtering
// =====================
Individual gen_random_individual(const Faculty& faculty) {
    Individual ind;
    ind.chromosome.resize(0);

    // Map event_id → (course_id, lecture_idx)
    vector<tuple<int,int>> event_map;
    for (unsigned c = 0; c < faculty.Courses(); ++c) {
        for (int l = 0; l < faculty.CourseVector(c).Lectures(); ++l) {
            event_map.push_back({(int)c, l});
        }
    }

    int total_periods = faculty.Periods();
    int total_rooms = faculty.Rooms();
    int total_courses = faculty.Courses();
    int total_curricula = faculty.Curricula();

    vector<vector<bool>> room_occupied(total_periods, vector<bool>(total_rooms + 1, false));
    vector<vector<bool>> course_scheduled(total_courses, vector<bool>(total_periods, false));
    vector<vector<int>> curriculum_count(total_curricula, vector<int>(total_periods, 0));

    Domain domain = build_initial_domains(faculty, event_map);
    vector<bool> assigned(event_map.size(), false);
    ind.chromosome.resize(event_map.size());

    // MRV + random choice
    for (int step = 0; step < (int)event_map.size(); ++step) {
        // Pick unassigned event with smallest domain
        int chosen_event = -1;
        size_t min_domain_size = SIZE_MAX;
        for (int e = 0; e < (int)event_map.size(); ++e) {
            if (assigned[e]) continue;

            // Filter domain based on current state
            vector<EventAssignment> filtered;
            for (auto& ea : domain[e]) {
                if (is_feasible(faculty, room_occupied, course_scheduled, curriculum_count, ea)) {
                    filtered.push_back(ea);
                }
            }
            domain[e] = std::move(filtered);

            if (domain[e].empty()) { // stuck → break to repair later
                chosen_event = e;
                min_domain_size = 0;
                break;
            }
            if (domain[e].size() < min_domain_size) {
                min_domain_size = domain[e].size();
                chosen_event = e;
            }
        }

        if (min_domain_size == 0) {
            // Stuck → fill rest randomly and fix later
            break;
        }

        // Choose random feasible slot for chosen_event
        auto& dom = domain[chosen_event];
        EventAssignment chosen_slot = dom[rand() % dom.size()];
        ind.chromosome[chosen_event] = chosen_slot;
        assigned[chosen_event] = true;

        // Update tracking
        room_occupied[chosen_slot.timeslot][chosen_slot.room_id] = true;
        course_scheduled[chosen_slot.course_id][chosen_slot.timeslot] = true;
        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(chosen_slot.course_id, g)) {
                curriculum_count[g][chosen_slot.timeslot]++;
            }
        }
    }

    // =====================
    // Min-conflicts repair if needed
    // =====================
    for (int e = 0; e < (int)event_map.size(); ++e) {
        if (!assigned[e]) {
            // Try to find slot with min conflicts
            auto [course_id, lecture_idx] = event_map[e];
            int best_conflicts = INT_MAX;
            EventAssignment best_slot = {course_id, lecture_idx, -1, -1};

            for (int period = 0; period < total_periods; ++period) {
                for (int room_id = 1; room_id <= total_rooms; ++room_id) {
                    EventAssignment ea = {course_id, lecture_idx, period, room_id};
                    if (!faculty.Available(course_id, period)) continue;

                    // Count conflicts
                    int conflicts = 0;
                    if (course_scheduled[course_id][period]) conflicts++;
                    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
                        if (faculty.CurriculumMember(course_id, g) && curriculum_count[g][period] > 0) {
                            conflicts++;
                        }
                    }
                    if (room_occupied[period][room_id]) conflicts++;

                    if (conflicts < best_conflicts) {
                        best_conflicts = conflicts;
                        best_slot = ea;
                    }
                }
            }

            ind.chromosome[e] = best_slot;
            assigned[e] = true;

            // Update tracking
            room_occupied[best_slot.timeslot][best_slot.room_id] = true;
            course_scheduled[best_slot.course_id][best_slot.timeslot] = true;
            for (unsigned g = 0; g < faculty.Curricula(); ++g) {
                if (faculty.CurriculumMember(best_slot.course_id, g)) {
                    curriculum_count[g][best_slot.timeslot]++;
                }
            }
        }
    }

    return ind;
}

// Individual gen_random_individual(const Faculty& faculty) {
//     Individual ind;

//     // Prepare chromosome with unassigned events
//     for (unsigned c = 0; c < faculty.Courses(); ++c) {
//         for (int l = 0; l < faculty.CourseVector(c).Lectures(); ++l) {
//             ind.chromosome.push_back({(int)c, l, -1, -1});
//         }
//     }

//     // Tracking structures
//     vector<vector<bool>> room_occupied(faculty.Periods(), vector<bool>(faculty.Rooms() + 1, false));
//     vector<vector<bool>> course_scheduled(faculty.Courses(), vector<bool>(faculty.Periods(), false));
//     vector<vector<int>> curriculum_count(faculty.Curricula(), vector<int>(faculty.Periods(), 0));

//     // Try to fill using backtracking
//     if (!assign_event(0, ind, faculty, room_occupied, course_scheduled, curriculum_count)) {
//         cerr << "No feasible full random individual could be generated.\n";
//     }

//     return ind;
// }

pair<int, vector<EventAssignment>> evaluate_fitness(Individual& ind, const Faculty& faculty) {
    int n_courses = faculty.Courses();
    int n_periods = faculty.Periods();
    int n_curricula = faculty.Curricula();
    int n_rooms = faculty.Rooms();

    vector<set<int>> course_rooms(n_courses);
    vector<set<int>> course_days(n_courses);
    vector<vector<int>> curriculum_periods(n_curricula, vector<int>(n_periods, 0));
    
    // Track conflicts
    vector<vector<bool>> room_occupied(n_periods, vector<bool>(n_rooms + 1, false));
    vector<vector<bool>> course_scheduled(n_courses, vector<bool>(n_periods, false));
    vector<vector<int>> curriculum_count(n_curricula, vector<int>(n_periods, 0));

    ind.pen.reset();
    
    // Calculate penalties including hard constraint violations
    for (const auto& a : ind.chromosome) {
        if (a.timeslot < 0 || a.timeslot >= n_periods || a.room_id <= 0 || a.room_id > n_rooms) {
            ind.pen.room_capacity += 1000; // Invalid assignment penalty
            continue;
        }

        // Hard constraint violations (treated as high penalties)
        
        // 1. Room conflict
        if (room_occupied[a.timeslot][a.room_id]) {
            ind.pen.room_capacity += 100; // Room double booking
        }
        room_occupied[a.timeslot][a.room_id] = true;
        
        // 2. Course conflict  
        if (course_scheduled[a.course_id][a.timeslot]) {
            ind.pen.room_capacity += 100; // Course double booking
        }
        course_scheduled[a.course_id][a.timeslot] = true;
        
        // 3. Curriculum conflict
        for (int g = 0; g < n_curricula; ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                if (curriculum_count[g][a.timeslot] > 0) {
                    ind.pen.room_capacity += 100; // Curriculum conflict
                }
                curriculum_count[g][a.timeslot]++;
            }
        }
        
        // 4. Availability
        if (!faculty.Available(a.course_id, a.timeslot)) {
            ind.pen.room_capacity += 50; // Unavailability violation
        }

        // Soft constraint penalties
        int n_students = faculty.CourseVector(a.course_id).Students();
        int cap = faculty.RoomVector(a.room_id).Capacity();
        if (n_students > cap) {
            ind.pen.room_capacity += (n_students - cap);
        }

        course_rooms[a.course_id].insert(a.room_id);
        int day = a.timeslot / faculty.PeriodsPerDay();
        course_days[a.course_id].insert(day);

        for (int g = 0; g < n_curricula; ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                curriculum_periods[g][a.timeslot]++;
            }
        }
    }

    // Room stability penalty
    for (int c = 0; c < n_courses; ++c) {
        if (course_rooms[c].size() > 1) {
            ind.pen.room_stability += static_cast<int>(course_rooms[c].size()) - 1;
        }
    }

    // Min working days penalty
    for (int c = 0; c < n_courses; ++c) {
        int required_days = faculty.CourseVector(c).MinWorkingDays();
        int actual_days = static_cast<int>(course_days[c].size());
        if (actual_days < required_days) {
            ind.pen.min_working_days += 5 * (required_days - actual_days);
        }
    }

    // Curriculum compactness penalty
    int ppd = faculty.PeriodsPerDay();
    for (int g = 0; g < n_curricula; ++g) {
        for (int p = 0; p < n_periods; ++p) {
            if (curriculum_periods[g][p] > 0) {
                bool is_first_in_day = (p % ppd == 0);
                bool is_last_in_day = (p % ppd == ppd - 1);

                bool left = (!is_first_in_day) && (curriculum_periods[g][p - 1] > 0);
                bool right = (!is_last_in_day) && (p + 1 < n_periods) && (curriculum_periods[g][p + 1] > 0);

                if (!left && !right) {
                    ind.pen.curriculum_compactness += 2;
                }
            }
        }
    }

    return {ind.pen.total(), ind.chromosome};
}

// Helper function to check for hard constraint violations
bool has_hard_constraint_violation(const EventAssignment& assign, const Faculty& faculty,
                                 const vector<vector<bool>>& room_occupied,
                                 const vector<vector<bool>>& course_scheduled,
                                 const vector<vector<int>>& curriculum_count) {
    
    
    // Check room conflict
    if (room_occupied[assign.timeslot][assign.room_id]) {
        return true;
    }
    
    // Check course conflict
    if (course_scheduled[assign.course_id][assign.timeslot]) {
        return true;
    }
    
    // Check curriculum conflict
    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(assign.course_id, g) && 
            curriculum_count[g][assign.timeslot] > 0) {
            return true;
        }
    }

    if (!faculty.Available(assign.course_id, assign.timeslot)) return true;
    
    return false;
}

Individual safe_course_crossover_direct(const Individual& p1, const Individual& p2, 
                                             const Faculty& faculty, double crossover_rate) {
    Individual child;
    child.chromosome = p1.chromosome;
    
    if ((rand() / (double)RAND_MAX) < crossover_rate) {
        // Group chromosome by course
        unordered_map<int, vector<int>> course_events;
        int event_idx = 0;
        
        for (unsigned c = 0; c < faculty.Courses(); ++c) {
            for (int l = 0; l < faculty.CourseVector(c).Lectures(); ++l) {
                course_events[c].push_back(event_idx++);
            }
        }
        
        // Track which resources are used as we build the child
        vector<vector<bool>> room_occupied(faculty.Periods(), vector<bool>(faculty.Rooms() + 1, false));
        vector<vector<bool>> course_scheduled(faculty.Courses(), vector<bool>(faculty.Periods(), false));
        vector<vector<int>> curriculum_count(faculty.Curricula(), vector<int>(faculty.Periods(), 0));
        
        // First pass: inherit courses from parent 1 and track usage
        for (const auto& [course_id, events] : course_events) {
            if (rand() % 2 == 1) { // Keep from parent 1
                for (int event_idx : events) {
                    const auto& assign = child.chromosome[event_idx];
                    update_tracking_structures(assign, faculty, room_occupied, course_scheduled, curriculum_count);
                }
            }
        }
        
        // Second pass: try to inherit from parent 2, with conflict resolution
        for (const auto& [course_id, events] : course_events) {
            if (rand() % 2 == 0) { // Try to take from parent 2
                bool can_inherit_all = true;
                
                // Check if we can inherit all lectures of this course from parent 2
                for (int event_idx : events) {
                    const auto& assign = p2.chromosome[event_idx];
                    if (has_hard_constraint_violation(assign, faculty, room_occupied, course_scheduled, curriculum_count)) {
                        can_inherit_all = false;
                        break;
                    }
                }
                
                if (can_inherit_all) {
                    // Remove old chromosome from tracking
                    for (int event_idx : events) {
                        const auto& old_assign = child.chromosome[event_idx];
                        remove_from_tracking_structures(old_assign, faculty, room_occupied, course_scheduled, curriculum_count);
                    }
                    
                    // Add new chromosome from parent 2
                    for (int event_idx : events) {
                        child.chromosome[event_idx] = p2.chromosome[event_idx];
                        const auto& assign = child.chromosome[event_idx];
                        update_tracking_structures(assign, faculty, room_occupied, course_scheduled, curriculum_count);
                    }
                }
            }
        }
    }
    
    return child;
}

EventAssignment find_feasible_assignment(int course_id, int lecture_idx, const Faculty& faculty,
                                       const vector<vector<bool>>& room_occupied,
                                       const vector<vector<bool>>& course_scheduled,
                                       const vector<vector<int>>& curriculum_count) {
    
    vector<pair<int, int>> feasible_slots;
    
    for (int period = 0; period < faculty.Periods(); ++period) {
        // Check availability
        if (!faculty.Available(course_id, period)) continue;
        
        // Check course conflict
        if (course_scheduled[course_id][period]) continue;
        
        // Check curriculum conflict
        bool curriculum_conflict = false;
        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(course_id, g) && curriculum_count[g][period] > 0) {
                curriculum_conflict = true;
                break;
            }
        }
        if (curriculum_conflict) continue;
        
        // Check room availability
        for (int room = 1; room <= faculty.Rooms(); ++room) {
            if (!room_occupied[period][room]) {
                feasible_slots.push_back({period, room});
            }
        }
    }
    
    if (!feasible_slots.empty()) {
        auto [period, room] = feasible_slots[rand() % feasible_slots.size()];
        return {course_id, lecture_idx, period, room};
    }
    
    return {course_id, lecture_idx, -1, -1}; // No feasible assignment found
}

void constraint_aware_mutation(Individual& ind, const Faculty& faculty, double mutation_rate = 0.1) {
    // Build current state
    vector<vector<bool>> room_occupied(faculty.Periods(), vector<bool>(faculty.Rooms() + 1, false));
    vector<vector<bool>> course_scheduled(faculty.Courses(), vector<bool>(faculty.Periods(), false));
    vector<vector<int>> curriculum_count(faculty.Curricula(), vector<int>(faculty.Periods(), 0));
    
    // Mark all current chromosome
    for (const auto& assign : ind.chromosome) {
        update_tracking_structures(assign, faculty, room_occupied, course_scheduled, curriculum_count);
    }
    
    for (int i = 0; i < ind.chromosome.size(); ++i) {
        if ((rand() / (double)RAND_MAX) < mutation_rate) {
            EventAssignment& assign = ind.chromosome[i];
            
            // Remove current assignment from tracking
            remove_from_tracking_structures(assign, faculty, room_occupied, course_scheduled, curriculum_count);
            
            // Try to find a better feasible assignment
            EventAssignment new_assign = find_feasible_assignment(assign.course_id, assign.lecture_idx, faculty, room_occupied, course_scheduled, curriculum_count);
            
            if (new_assign.timeslot >= 0) {
                assign = new_assign;
            } else {
                // If no feasible assignment, try limited random changes
                cout << "Hail Hydra!" << endl;
                // vector<pair<int, int>> candidate_slots;
                // for (int p = 0; p < faculty.Periods(); ++p) {
                //     if (faculty.Available(assign.course_id, p) && !course_scheduled[assign.course_id][p]) {
                //         for (int r = 1; r <= faculty.Rooms(); ++r) {
                //             candidate_slots.push_back({p, r});
                //         }
                //     }
                // }
                
                // if (!candidate_slots.empty()) {
                //     auto [new_period, new_room] = candidate_slots[rand() % candidate_slots.size()];
                //     assign.timeslot = new_period;
                //     assign.room_id = new_room;
                // }
            }
            
            // Add (potentially modified) assignment back to tracking
            update_tracking_structures(assign, faculty, room_occupied, course_scheduled, curriculum_count);
        }
    }
}

Individual tournament_selection(const vector<Individual>& population, int k = 3) {
    Individual best;
    best.fitness = INT_MAX;
    for (int i = 0; i < k; ++i) {
        int r = rand() % population.size();
        if (population[r].fitness < best.fitness) {
            best = population[r];
        }
    }
    return best;
}

int main(int argc, char* argv[]) {
    if (argc != 2) {
        cerr << "Usage: " << argv[0] << " <input_file>\n";
        return 1;
    }

    Faculty faculty(argv[1]);

    const int POP_SIZE = 50;
    const int MAX_GENERATIONS = 500;
    const double CROSSOVER_RATE = 0.8;
    const double MUTATION_RATE = 0.15;

    vector<Individual> population(POP_SIZE);

    for (auto& ind : population) {
        ind = gen_random_individual(faculty);
        tie(ind.fitness, ind.chromosome) = evaluate_fitness(ind, faculty);
    }

    sort(population.begin(), population.end()); 
    Individual best_overall = population[0];
    cout << "Initial best fitness: " << best_overall.fitness << endl;
    best_overall.printPen();

    for (int gen = 0; gen < MAX_GENERATIONS or best_overall.fitness == 0; ++gen) {
        vector<Individual> new_population;

        while (new_population.size() < POP_SIZE) {
            Individual parent1 = tournament_selection(population);
            Individual parent2 = tournament_selection(population);
            
            Individual child = safe_course_crossover_direct(parent1, parent2, faculty, CROSSOVER_RATE);
            constraint_aware_mutation(child, faculty, MUTATION_RATE);
            
            tie(child.fitness, child.chromosome) = evaluate_fitness(child, faculty);
            new_population.push_back(child);
        }
        population = std::move(new_population);
        sort(population.begin(), population.end());

        if (population[0].fitness < best_overall.fitness) {
            best_overall = population[0];
            cout << "New best at generation " << gen + 1 << ": " << best_overall.fitness << endl;
            best_overall.printPen();
        }

        if (gen % 10 == 0) {
            cout << "Generation " << gen + 1 << ": Best = " << population[0].fitness << endl;
        }
        
        if (best_overall.fitness == 0) {
            cout << "Perfect solution found!" << endl;
            break;
        }
    }

    cout << "\nFinal best solution:\nFitness: " << best_overall.fitness << endl;
    best_overall.printPen();

    // Output solution (same as before)
    ofstream outfile("output/my_sol01.out");
    if (!outfile) {
        cerr << "Failed to open output file.\n";
        return 1;
    }

    for (const auto& a : best_overall.chromosome) {
        int day = a.timeslot / faculty.PeriodsPerDay();
        int day_period = a.timeslot % faculty.PeriodsPerDay();
        outfile << faculty.CourseVector(a.course_id).Name() << " " 
                << faculty.RoomVector(a.room_id).Name() << " " 
                << day << " " << day_period << "\n";
    }

    outfile.close();
    
    return 0;
}