#include <iostream>
#include <numeric>
#include <random>
#include <set>
#include <fstream>
#include <unordered_set>
#include <unordered_map>
#include <queue>
#include <algorithm>
#include <climits>
#include <chrono>
#include "header/faculty.h"

using namespace std;

struct EventAssignment {
    int course_id;
    int lecture_idx;
    int timeslot;
    int room_id;
    
    EventAssignment() : course_id(-1), lecture_idx(-1), timeslot(-1), room_id(-1) {}
    EventAssignment(int c, int l, int t, int r) : course_id(c), lecture_idx(l), timeslot(t), room_id(r) {}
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

struct Solution {
    vector<EventAssignment> assignments;
    int fitness = INT_MAX;
    Penalty pen;
    
    void calculate_fitness(const Faculty& faculty);
    bool is_feasible(const Faculty& faculty) const;
    bool has_hard_constraint_violations(const Faculty& faculty) const;
};

class TimetableSolver {
private:
    const Faculty& faculty;
    int total_events;
    vector<pair<int, int>> event_to_course_lecture;
    mt19937 rng;
    
    // Conflict tracking - ALWAYS kept in sync with solution
    vector<vector<int>> room_schedule;     // room_schedule[room][period] = event_id (-1 if free)
    vector<vector<int>> course_schedule;   // course_schedule[course][period] = event_id (-1 if free)
    vector<vector<set<int>>> curriculum_schedule; // curriculum_schedule[curriculum][period] = set of event_ids
    
public:
    TimetableSolver(const Faculty& f) : faculty(f), rng(chrono::steady_clock::now().time_since_epoch().count()) {
        initialize();
    }
    
    void initialize();
    Solution construct_initial_solution();
    Solution ils_solve(int max_iterations = 1000, int perturbation_strength = 10);
    
    // Local search methods
    bool kempe_chain_move(Solution& sol);
    bool matching_improvement(Solution& sol);
    bool simple_swap_move(Solution& sol);
    Solution local_search(Solution sol);
    
    // Perturbation
    Solution perturb_solution(const Solution& sol, int strength);
    
    // Constraint checking
    bool is_hard_constraint_satisfied(int event_id, int period, int room, const Solution& sol) const;
    bool can_swap_events(int event1, int event2, const Solution& sol) const;
    void update_tracking_structures(const Solution& sol);
    
    // Assignment operations that maintain feasibility
    bool try_assign_event(Solution& sol, int event_id, int period, int room);
    bool try_swap_events(Solution& sol, int event1, int event2);

    int get_total_events() const { return total_events; }
};

void TimetableSolver::initialize() {
    total_events = 0;
    for (int i = 0; i < faculty.Courses(); ++i) {
        int lectures = faculty.CourseVector(i).Lectures();
        for (int j = 0; j < lectures; ++j) {
            event_to_course_lecture.push_back({i, j});
            total_events++;
        }
    }
    
    room_schedule.assign(faculty.Rooms() + 1, vector<int>(faculty.Periods(), -1));
    course_schedule.assign(faculty.Courses(), vector<int>(faculty.Periods(), -1));
    curriculum_schedule.assign(faculty.Curricula(), vector<set<int>>(faculty.Periods()));
}

bool TimetableSolver::is_hard_constraint_satisfied(int event_id, int period, int room, const Solution& sol) const {
    auto [course_id, _] = event_to_course_lecture[event_id];
    
    // H1: Availability constraint
    if (!faculty.Available(course_id, period)) return false;
    
    // H2: Room occupancy constraint
    if (room_schedule[room][period] != -1 && room_schedule[room][period] != event_id) return false;
    
    // H3: Course conflicts constraint  
    if (course_schedule[course_id][period] != -1 && course_schedule[course_id][period] != event_id) return false;
    
    // H4: Curriculum conflicts constraint
    for (int g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(course_id, g)) {
            const auto& curriculum_events = curriculum_schedule[g][period];
            for (int other_event : curriculum_events) {
                if (other_event != event_id) return false;
            }
        }
    }
    
    return true;
}

void TimetableSolver::update_tracking_structures(const Solution& sol) {
    // Reset all tracking structures
    for (auto& row : room_schedule) fill(row.begin(), row.end(), -1);
    for (auto& row : course_schedule) fill(row.begin(), row.end(), -1);
    for (auto& curr : curriculum_schedule) {
        for (auto& period_set : curr) period_set.clear();
    }
    
    // Rebuild from solution
    for (int event_id = 0; event_id < sol.assignments.size(); ++event_id) {
        const auto& a = sol.assignments[event_id];
        if (a.timeslot == -1 || a.room_id == -1) continue;
        
        room_schedule[a.room_id][a.timeslot] = event_id;
        course_schedule[a.course_id][a.timeslot] = event_id;
        
        for (int g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                curriculum_schedule[g][a.timeslot].insert(event_id);
            }
        }
    }
}

bool TimetableSolver::try_assign_event(Solution& sol, int event_id, int period, int room) {
    if (!is_hard_constraint_satisfied(event_id, period, room, sol)) {
        return false;
    }
    
    // Remove old assignment from tracking
    const auto& old_assign = sol.assignments[event_id];
    if (old_assign.timeslot != -1 && old_assign.room_id != -1) {
        room_schedule[old_assign.room_id][old_assign.timeslot] = -1;
        course_schedule[old_assign.course_id][old_assign.timeslot] = -1;
        
        for (int g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(old_assign.course_id, g)) {
                curriculum_schedule[g][old_assign.timeslot].erase(event_id);
            }
        }
    }
    
    // Make new assignment
    auto [course_id, lecture_idx] = event_to_course_lecture[event_id];
    sol.assignments[event_id] = EventAssignment(course_id, lecture_idx, period, room);
    
    // Update tracking structures
    room_schedule[room][period] = event_id;
    course_schedule[course_id][period] = event_id;
    
    for (int g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(course_id, g)) {
            curriculum_schedule[g][period].insert(event_id);
        }
    }
    
    return true;
}

bool TimetableSolver::can_swap_events(int event1, int event2, const Solution& sol) const {
    const auto& a1 = sol.assignments[event1];
    const auto& a2 = sol.assignments[event2];
    
    if (a1.timeslot == -1 || a2.timeslot == -1) return false;
    
    // Check if event1 can go to event2's slot
    if (!is_hard_constraint_satisfied(event1, a2.timeslot, a2.room_id, sol)) return false;
    
    // Check if event2 can go to event1's slot  
    if (!is_hard_constraint_satisfied(event2, a1.timeslot, a1.room_id, sol)) return false;
    
    return true;
}

bool TimetableSolver::try_swap_events(Solution& sol, int event1, int event2) {
    if (!can_swap_events(event1, event2, sol)) return false;
    
    const auto& a1 = sol.assignments[event1];
    const auto& a2 = sol.assignments[event2];
    
    // Temporarily remove both events from tracking
    room_schedule[a1.room_id][a1.timeslot] = -1;
    room_schedule[a2.room_id][a2.timeslot] = -1;
    course_schedule[a1.course_id][a1.timeslot] = -1;
    course_schedule[a2.course_id][a2.timeslot] = -1;
    
    for (int g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(a1.course_id, g)) {
            curriculum_schedule[g][a1.timeslot].erase(event1);
        }
        if (faculty.CurriculumMember(a2.course_id, g)) {
            curriculum_schedule[g][a2.timeslot].erase(event2);
        }
    }
    
    // Perform the swap
    sol.assignments[event1].timeslot = a2.timeslot;
    sol.assignments[event1].room_id = a2.room_id;
    sol.assignments[event2].timeslot = a1.timeslot;
    sol.assignments[event2].room_id = a1.room_id;
    
    // Update tracking with new assignments
    room_schedule[a2.room_id][a2.timeslot] = event1;
    room_schedule[a1.room_id][a1.timeslot] = event2;
    course_schedule[a1.course_id][a2.timeslot] = event1;
    course_schedule[a2.course_id][a1.timeslot] = event2;
    
    for (int g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(a1.course_id, g)) {
            curriculum_schedule[g][a2.timeslot].insert(event1);
        }
        if (faculty.CurriculumMember(a2.course_id, g)) {
            curriculum_schedule[g][a1.timeslot].insert(event2);
        }
    }
    
    return true;
}

Solution TimetableSolver::construct_initial_solution() {
    Solution sol;
    sol.assignments.resize(total_events);
    
    // Reset tracking structures
    for (auto& row : room_schedule) fill(row.begin(), row.end(), -1);
    for (auto& row : course_schedule) fill(row.begin(), row.end(), -1);
    for (auto& curr : curriculum_schedule) {
        for (auto& period_set : curr) period_set.clear();
    }
    
    // Priority-based assignment: assign events in order of constraint difficulty
    vector<int> event_order(total_events);
    iota(event_order.begin(), event_order.end(), 0);
    
    // Sort by constraint difficulty (courses with fewer available slots first)
    sort(event_order.begin(), event_order.end(), [&](int e1, int e2) {
        auto [c1, _1] = event_to_course_lecture[e1];
        auto [c2, _2] = event_to_course_lecture[e2];
        
        int available_slots_1 = 0, available_slots_2 = 0;
        
        for (int p = 0; p < faculty.Periods(); ++p) {
            if (faculty.Available(c1, p)) available_slots_1++;
            if (faculty.Available(c2, p)) available_slots_2++;
        }
        
        return available_slots_1 < available_slots_2;
    });
    
    // Assign events maintaining hard constraints
    for (int event_id : event_order) {
        auto [course_id, lecture_idx] = event_to_course_lecture[event_id];
        
        vector<pair<int, int>> valid_slots;
        
        // Find ALL valid (period, room) combinations
        for (int period = 0; period < faculty.Periods(); ++period) {
            // Check availability constraint
            if (!faculty.Available(course_id, period)) continue;
            
            // Check course conflict constraint
            if (course_schedule[course_id][period] != -1) continue;
            
            // Check curriculum conflict constraint
            bool curriculum_conflict = false;
            for (int g = 0; g < faculty.Curricula(); ++g) {
                if (faculty.CurriculumMember(course_id, g)) {
                    if (!curriculum_schedule[g][period].empty()) {
                        curriculum_conflict = true;
                        break;
                    }
                }
            }
            if (curriculum_conflict) continue;
            
            // Check available rooms in this period
            for (int room = 1; room <= faculty.Rooms(); ++room) {
                if (room_schedule[room][period] == -1) {
                    valid_slots.push_back({period, room});
                }
            }
        }
        
        if (valid_slots.empty()) {
            cerr << "ERROR: No valid assignment found for event " << event_id 
                 << " (course " << faculty.CourseVector(course_id).Name() << ")" << endl;
            // This should not happen with a well-formed input
            sol.assignments[event_id] = EventAssignment(course_id, lecture_idx, -1, -1);
            continue;
        }
        
        // Choose best slot based on soft constraints
        sort(valid_slots.begin(), valid_slots.end(), [&](const pair<int,int>& a, const pair<int,int>& b) {
            int students = faculty.CourseVector(course_id).Students();
            int cap_a = faculty.RoomVector(a.second).Capacity();
            int cap_b = faculty.RoomVector(b.second).Capacity();
            
            // Prefer rooms that fit the students
            bool fits_a = (cap_a >= students);
            bool fits_b = (cap_b >= students);
            
            if (fits_a != fits_b) return fits_a > fits_b;
            
            // Among fitting rooms, prefer smaller ones (less waste)
            if (fits_a && fits_b) return cap_a < cap_b;
            
            // Among non-fitting rooms, prefer larger ones (less penalty)
            return cap_a > cap_b;
        });
        
        auto [period, room] = valid_slots[0];
        
        // Assign and update tracking structures
        sol.assignments[event_id] = EventAssignment(course_id, lecture_idx, period, room);
        room_schedule[room][period] = event_id;
        course_schedule[course_id][period] = event_id;
        
        for (int g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(course_id, g)) {
                curriculum_schedule[g][period].insert(event_id);
            }
        }
    }
    
    sol.calculate_fitness(faculty);
    return sol;
}

bool Solution::has_hard_constraint_violations(const Faculty& faculty) const {
    vector<vector<bool>> room_occupancy(faculty.Periods(), vector<bool>(faculty.Rooms() + 1, false));
    vector<vector<bool>> course_period_assigned(faculty.Courses(), vector<bool>(faculty.Periods(), false));
    vector<vector<int>> curriculum_period_lectures(faculty.Curricula(), vector<int>(faculty.Periods(), 0));
    
    for (int event_id = 0; event_id < assignments.size(); ++event_id) {
        const auto& a = assignments[event_id];
        if (a.timeslot == -1 || a.room_id == -1) {
            cout << "VIOLATION: Unassigned event " << event_id << endl;
            return true;
        }
        
        // H1: Availability
        if (!faculty.Available(a.course_id, a.timeslot)) {
            cout << "VIOLATION: Course " << a.course_id << " not available at period " << a.timeslot << endl;
            return true;
        }
        
        // H2: Room conflicts
        if (room_occupancy[a.timeslot][a.room_id]) {
            cout << "VIOLATION: Room " << a.room_id << " double-booked at period " << a.timeslot << endl;
            return true;
        }
        room_occupancy[a.timeslot][a.room_id] = true;
        
        // H3: Course conflicts
        if (course_period_assigned[a.course_id][a.timeslot]) {
            cout << "VIOLATION: Course " << a.course_id << " double-booked at period " << a.timeslot << endl;
            return true;
        }
        course_period_assigned[a.course_id][a.timeslot] = true;
        
        // H4: Curriculum conflicts
        for (int g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                if (curriculum_period_lectures[g][a.timeslot] > 0) {
                    cout << "VIOLATION: Curriculum " << g << " conflict at period " << a.timeslot << endl;
                    return true;
                }
                curriculum_period_lectures[g][a.timeslot]++;
            }
        }
    }
    
    return false;
}

bool Solution::is_feasible(const Faculty& faculty) const {
    return !has_hard_constraint_violations(faculty);
}

void Solution::calculate_fitness(const Faculty& faculty) {
    pen.reset();
    
    int n_courses = faculty.Courses();
    int n_periods = faculty.Periods();
    int n_curricula = faculty.Curricula();
    
    vector<set<int>> course_rooms(n_courses);
    vector<set<int>> course_days(n_courses);
    vector<vector<int>> curriculum_periods(n_curricula, vector<int>(n_periods, 0));
    
    for (const auto& a : assignments) {
        if (a.timeslot == -1 || a.room_id == -1) continue;
        
        // S1: Room capacity (soft constraint)
        int students = faculty.CourseVector(a.course_id).Students();
        int capacity = faculty.RoomVector(a.room_id).Capacity();
        if (students > capacity) {
            pen.room_capacity += (students - capacity);
        }
        
        // S2: Room stability tracking
        course_rooms[a.course_id].insert(a.room_id);
        
        // S3: Min working days tracking
        int day = a.timeslot / faculty.PeriodsPerDay();
        course_days[a.course_id].insert(day);
        
        // S4: Curriculum compactness tracking
        for (int g = 0; g < n_curricula; ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                curriculum_periods[g][a.timeslot]++;
            }
        }
    }
    
    // S2: Room stability penalty
    for (int c = 0; c < n_courses; ++c) {
        if (course_rooms[c].size() > 1) {
            pen.room_stability += static_cast<int>(course_rooms[c].size()) - 1;
        }
    }
    
    // S3: Min working days penalty
    for (int c = 0; c < n_courses; ++c) {
        int required_days = faculty.CourseVector(c).MinWorkingDays();
        int actual_days = static_cast<int>(course_days[c].size());
        if (actual_days < required_days) {
            pen.min_working_days += 5 * (required_days - actual_days);
        }
    }
    
    // S4: Curriculum compactness penalty
    int ppd = faculty.PeriodsPerDay();
    for (int g = 0; g < n_curricula; ++g) {
        for (int p = 0; p < n_periods; ++p) {
            if (curriculum_periods[g][p] > 0) {
                bool is_first = (p % ppd == 0);
                bool is_last = (p % ppd == ppd - 1);
                
                bool left = (!is_first) && (curriculum_periods[g][p - 1] > 0);
                bool right = (!is_last) && (p + 1 < n_periods) && (curriculum_periods[g][p + 1] > 0);
                
                if (!left && !right) {
                    pen.curriculum_compactness += 2;
                }
            }
        }
    }
    
    fitness = pen.total();
}

bool TimetableSolver::simple_swap_move(Solution& sol) {
    int initial_fitness = sol.fitness;
    
    for (int attempt = 0; attempt < min(100, total_events); ++attempt) {
        int event_id = rng() % total_events;
        auto [course_id, lecture_idx] = event_to_course_lecture[event_id];
        
        const auto& current = sol.assignments[event_id];
        if (current.timeslot == -1) continue;
        
        // Try different periods (keeping same room)
        for (int new_period = 0; new_period < faculty.Periods(); ++new_period) {
            if (new_period == current.timeslot) continue;
            
            if (try_assign_event(sol, event_id, new_period, current.room_id)) {
                sol.calculate_fitness(faculty);
                if (sol.fitness < initial_fitness) {
                    return true;
                } else {
                    // Revert - restore original assignment
                    try_assign_event(sol, event_id, current.timeslot, current.room_id);
                }
            }
        }
        
        // Try different rooms (keeping same period)
        for (int new_room = 1; new_room <= faculty.Rooms(); ++new_room) {
            if (new_room == current.room_id) continue;
            
            if (try_assign_event(sol, event_id, current.timeslot, new_room)) {
                sol.calculate_fitness(faculty);
                if (sol.fitness < initial_fitness) {
                    return true;
                } else {
                    // Revert
                    try_assign_event(sol, event_id, current.timeslot, current.room_id);
                }
            }
        }
    }
    
    return false;
}

bool TimetableSolver::kempe_chain_move(Solution& sol) {
    int initial_fitness = sol.fitness;
    
    for (int attempt = 0; attempt < 50; ++attempt) {
        int event1 = rng() % total_events;
        int event2 = rng() % total_events;
        
        if (event1 == event2) continue;
        
        // Try swapping two events
        if (try_swap_events(sol, event1, event2)) {
            sol.calculate_fitness(faculty);
            if (sol.fitness < initial_fitness) {
                return true;
            } else {
                // Revert the swap
                try_swap_events(sol, event1, event2); // Swap back
            }
        }
    }
    
    return false;
}

bool TimetableSolver::matching_improvement(Solution& sol) {
    int initial_fitness = sol.fitness;
    
    // For each period, try to optimally reassign rooms to minimize capacity violations
    for (int period = 0; period < faculty.Periods(); ++period) {
        vector<int> events_in_period;
        vector<int> available_rooms;
        
        // Collect events in this period
        for (int event_id = 0; event_id < total_events; ++event_id) {
            if (sol.assignments[event_id].timeslot == period) {
                events_in_period.push_back(event_id);
            }
        }
        
        if (events_in_period.size() <= 1) continue;
        
        // Collect all rooms (we'll reassign optimally)
        for (int room = 1; room <= faculty.Rooms(); ++room) {
            available_rooms.push_back(room);
        }
        
        if (events_in_period.size() > available_rooms.size()) continue;
        
        // Create cost matrix for assignment
        vector<vector<int>> cost_matrix(events_in_period.size(), vector<int>(available_rooms.size()));
        
        for (int i = 0; i < events_in_period.size(); ++i) {
            int event_id = events_in_period[i];
            auto [course_id, _] = event_to_course_lecture[event_id];
            int students = faculty.CourseVector(course_id).Students();
            
            for (int j = 0; j < available_rooms.size(); ++j) {
                int room = available_rooms[j];
                int capacity = faculty.RoomVector(room).Capacity();
                
                // Cost = capacity violation
                cost_matrix[i][j] = max(0, students - capacity);
            }
        }
        
        // Simple greedy matching (could use Hungarian algorithm for optimality)
        vector<bool> room_used(available_rooms.size(), false);
        vector<pair<int, int>> new_assignments;
        
        // Sort events by number of students (descending)
        vector<int> sorted_indices(events_in_period.size());
        iota(sorted_indices.begin(), sorted_indices.end(), 0);
        sort(sorted_indices.begin(), sorted_indices.end(), [&](int i, int j) {
            int event_i = events_in_period[i];
            int event_j = events_in_period[j];
            auto [course_i, _1] = event_to_course_lecture[event_i];
            auto [course_j, _2] = event_to_course_lecture[event_j];
            return faculty.CourseVector(course_i).Students() > faculty.CourseVector(course_j).Students();
        });
        
        for (int idx : sorted_indices) {
            int best_room_idx = -1;
            int best_cost = INT_MAX;
            
            for (int j = 0; j < available_rooms.size(); ++j) {
                if (room_used[j]) continue;
                if (cost_matrix[idx][j] < best_cost) {
                    best_cost = cost_matrix[idx][j];
                    best_room_idx = j;
                }
            }
            
            if (best_room_idx != -1) {
                new_assignments.push_back({events_in_period[idx], available_rooms[best_room_idx]});
                room_used[best_room_idx] = true;
            }
        }
        
        // Apply new room assignments if they improve fitness
        Solution temp_sol = sol;
        for (auto [event_id, new_room] : new_assignments) {
            temp_sol.assignments[event_id].room_id = new_room;
        }
        
        temp_sol.calculate_fitness(faculty);
        
        if (temp_sol.fitness < initial_fitness && temp_sol.is_feasible(faculty)) {
            sol = temp_sol;
            update_tracking_structures(sol);
            return true;
        }
    }
    
    return false;
}

Solution TimetableSolver::local_search(Solution sol) {
    bool improved = true;
    int iterations = 0;
    const int MAX_LS_ITERATIONS = 100;
    
    update_tracking_structures(sol);
    
    while (improved && iterations < MAX_LS_ITERATIONS) {
        improved = false;
        iterations++;
        
        int old_fitness = sol.fitness;
        
        // Try different local search moves in order of effectiveness
        if (simple_swap_move(sol)) {
            improved = true;
            cout << "Simple move improved fitness from " << old_fitness << " to " << sol.fitness << endl;
            continue;
        }
        
        if (matching_improvement(sol)) {
            improved = true;
            cout << "Matching improved fitness from " << old_fitness << " to " << sol.fitness << endl;
            continue;
        }
        
        if (kempe_chain_move(sol)) {
            improved = true;
            cout << "Kempe chain improved fitness from " << old_fitness << " to " << sol.fitness << endl;
            continue;
        }
    }
    
    // Verify no hard constraints are violated
    if (sol.has_hard_constraint_violations(faculty)) {
        cerr << "ERROR: Hard constraints violated after local search!" << endl;
    }
    
    return sol;
}

Solution TimetableSolver::perturb_solution(const Solution& sol, int strength) {
    Solution perturbed = sol;
    update_tracking_structures(perturbed);
    
    for (int i = 0; i < strength; ++i) {
        int event_id = rng() % total_events;
        auto [course_id, lecture_idx] = event_to_course_lecture[event_id];
        
        // Find valid alternative assignments
        vector<pair<int, int>> valid_alternatives;
        for (int period = 0; period < faculty.Periods(); ++period) {
            for (int room = 1; room <= faculty.Rooms(); ++room) {
                if (is_hard_constraint_satisfied(event_id, period, room, perturbed)) {
                    valid_alternatives.push_back({period, room});
                }
            }
        }
        
        if (!valid_alternatives.empty()) {
            auto [new_period, new_room] = valid_alternatives[rng() % valid_alternatives.size()];
            try_assign_event(perturbed, event_id, new_period, new_room);
        }
    }
    
    perturbed.calculate_fitness(faculty);
    
    // Verify perturbation maintains feasibility
    if (perturbed.has_hard_constraint_violations(faculty)) {
        cerr << "ERROR: Perturbation violated hard constraints!" << endl;
        return sol; // Return original if perturbation failed
    }
    
    return perturbed;
}

Solution TimetableSolver::ils_solve(int max_iterations, int perturbation_strength) {
    cout << "Starting ILS with Kempe chains and matching..." << endl;
    
    // Construct initial feasible solution
    Solution current = construct_initial_solution();
    cout << "Initial solution fitness: " << current.fitness << endl;
    current.pen.print();
    
    // Verify initial solution is feasible
    if (current.has_hard_constraint_violations(faculty)) {
        cerr << "ERROR: Initial solution violates hard constraints!" << endl;
        return current;
    }
    
    // Apply local search to initial solution
    current = local_search(current);
    cout << "After initial local search: " << current.fitness << endl;
    
    Solution best = current;
    int stagnation = 0;
    const int MAX_STAGNATION = 100;
    
    for (int iter = 0; iter < max_iterations; ++iter) {
        // Perturbation phase
        Solution perturbed = perturb_solution(current, perturbation_strength);
        
        // Local search phase
        Solution candidate = local_search(perturbed);
        
        // Acceptance criterion with simulated annealing
        double temperature = 50.0 * exp(-3.0 * iter / max_iterations);
        bool accept = false;
        
        if (candidate.fitness < current.fitness) {
            accept = true;
            stagnation = 0;
        } else if (temperature > 0.1) {
            double prob = exp(-(candidate.fitness - current.fitness) / temperature);
            if ((rng() / (double)RAND_MAX) < prob) {
                accept = true;
            }
        }
        
        if (accept) {
            current = candidate;
        } else {
            stagnation++;
        }
        
        // Update global best
        if (candidate.fitness < best.fitness) {
            best = candidate;
            cout << "*** New best at iteration " << iter + 1 << ": " << best.fitness << " ***" << endl;
            best.pen.print();
            stagnation = 0;
        }
        
        // Adaptive perturbation strength based on progress
        if (stagnation > MAX_STAGNATION) {
            perturbation_strength = min(perturbation_strength + 3, total_events / 3);
            stagnation = 0;
            cout << "Increased perturbation strength to " << perturbation_strength << endl;
        } else if (iter % 50 == 0 && stagnation < 10) {
            perturbation_strength = max(perturbation_strength - 1, 2);
        }
        
        // Progress reporting
        if (iter % 25 == 0) {
            cout << "Iteration " << iter + 1 << ": Current = " << current.fitness 
                 << ", Best = " << best.fitness << ", Stagnation = " << stagnation 
                 << ", Temp = " << temperature << endl;
        }
        
        // Early termination for optimal solution
        if (best.fitness == 0) {
            cout << "Optimal solution found at iteration " << iter + 1 << "!" << endl;
            break;
        }
        
        // Restart mechanism for very long stagnation
        if (stagnation > MAX_STAGNATION * 2) {
            cout << "Long stagnation detected, generating new solution..." << endl;
            current = construct_initial_solution();
            current = local_search(current);
            stagnation = 0;
            perturbation_strength = 5; // Reset perturbation strength
        }
    }
    
    // Final feasibility check
    if (best.has_hard_constraint_violations(faculty)) {
        cerr << "ERROR: Final solution violates hard constraints!" << endl;
    } else {
        cout << "Final solution is feasible (no hard constraint violations)." << endl;
    }
    
    return best;
}

int main(int argc, char* argv[]) {
    if (argc != 2) {
        cerr << "Usage: " << argv[0] << " <input_file>" << endl;
        return 1;
    }
    
    Faculty faculty(argv[1]);
    TimetableSolver solver(faculty);
    
    auto start_time = chrono::steady_clock::now();
    
    // Run ILS with more iterations and adaptive parameters
    Solution best_solution = solver.ils_solve(1000, 5);
    
    auto end_time = chrono::steady_clock::now();
    auto duration = chrono::duration_cast<chrono::seconds>(end_time - start_time);
    
    cout << "\n=== FINAL RESULTS ===" << endl;
    cout << "Solving completed in " << duration.count() << " seconds" << endl;
    cout << "Final best fitness: " << best_solution.fitness << endl;
    best_solution.pen.print();
    
    // Verify solution feasibility one more time
    if (best_solution.has_hard_constraint_violations(faculty)) {
        cerr << "CRITICAL ERROR: Final solution violates hard constraints!" << endl;
        return 1;
    }
    
    // Count assigned events
    int assigned_events = 0;
    for (const auto& a : best_solution.assignments) {
        if (a.timeslot != -1 && a.room_id != -1) assigned_events++;
    }
    cout << "Total events assigned: " << assigned_events << "/" << solver.get_total_events() << endl;
    
    // Write solution to file
    ofstream outfile("output/my_sol01.out");
    if (!outfile) {
        cerr << "Failed to open output file.\n";
        return 1;
    }
    
    for (const auto& a : best_solution.assignments) {
        if (a.timeslot == -1 || a.room_id == -1) {
            cerr << "Warning: Unassigned event found in final solution!" << endl;
            continue;
        }
        
        int day = a.timeslot / faculty.PeriodsPerDay();
        int day_period = a.timeslot % faculty.PeriodsPerDay();
        outfile << faculty.CourseVector(a.course_id).Name() << " " 
                << faculty.RoomVector(a.room_id).Name() << " " 
                << day << " " << day_period << "\n";
    }
    
    outfile.close();
    cout << "Solution written to output/my_sol00.out" << endl;
    
    return 0;
}