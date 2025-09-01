#include <iostream>
#include <numeric>
#include <random>
#include <set>
#include <fstream>
#include <unordered_set>
#include "header/faculty.h"

using namespace std;

struct EventAssignment {
    int course_id;
    int lecture_idx;
    int timeslot;
    int room_id;
};

using Domain = unordered_map<int, vector<EventAssignment>>;
// key = event_id, value = list of feasible slots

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
    vector<int> chromosome; // Permutation of event_ids (0 .. total_events-1)
    int fitness = 0;
    vector<EventAssignment> assignments; // Store assignments for easy access
    Penalty pen;

    bool operator<(const Individual& other) const {
        return fitness < other.fitness;
    }

    void printPen() const {
        pen.print();
    }
};

Individual gen_random_individual(const Faculty& faculty) {
    Individual ind; // Each individual is a whole timetable on its own

    int total_events = 0;
    for (unsigned i = 0; i < faculty.Courses(); ++i) {
        total_events += faculty.CourseVector(i).Lectures();
    }

    ind.chromosome.resize(total_events);
    iota(ind.chromosome.begin(), ind.chromosome.end(), 0);  // Fill with 0..N-1
    shuffle(ind.chromosome.begin(), ind.chromosome.end(), default_random_engine(rand()));

    return ind;
}

bool is_feasible(const Faculty& faculty, const vector<vector<bool>>& room_occupancy, const vector<vector<bool>>& course_period_assigned, const vector<vector<int>>& curriculum_period_lectures, const EventAssignment& assignment) {
    unsigned course_id = assignment.course_id;
    unsigned period = assignment.timeslot;
    unsigned room_id = assignment.room_id;
    
    // 1. Room already occupied?
    if (room_occupancy[period][room_id]) return false;

    // 2. Course already assigned in that period?
    if (course_period_assigned[course_id][period]) return false;

    // 3. Curriculum conflict?
    for (unsigned g = 0; g < faculty.Curricula(); ++g) {
        if (faculty.CurriculumMember(course_id, g)) {
            if (curriculum_period_lectures[g][period] > 0) return false;
        }
    }

    // 4. Unavailable
    if (!faculty.Available(course_id, period)) return false;

    return true;
}

// Helper function to extract course and lecture information from event_id
pair<int, int> get_course_lecture_info(int event_id, const Faculty& faculty) {
    int course_id, lecture_idx, cumulative = 0;
    
    for (unsigned i = 0; i < faculty.Courses(); ++i) {
        int n_lectures = faculty.CourseVector(i).Lectures();
        if (event_id < cumulative + n_lectures) {
            course_id = i;
            lecture_idx = event_id - cumulative;
            return {course_id, lecture_idx};
        }
        cumulative += n_lectures;
    }
    
    // Should never reach here if event_id is valid
    return {-1, -1};
}

// Helper function to generate domain for a specific event
vector<EventAssignment> generate_event_domain(int event_id, const Faculty& faculty, 
    const vector<vector<bool>>& room_occupancy, 
    const vector<vector<bool>>& course_period_assigned,
    const vector<vector<int>>& curriculum_period_lectures) {
    
    vector<EventAssignment> event_domain;
    auto [course_id, lecture_idx] = get_course_lecture_info(event_id, faculty);
    
    if (course_id == -1) return event_domain; // Invalid event_id
    
    for (int period = 0; period < faculty.Periods(); ++period) {
        for (int room_id = 1; room_id <= faculty.Rooms(); ++room_id) {
            EventAssignment assign = { course_id, lecture_idx, period, room_id };
            if (is_feasible(faculty, room_occupancy, course_period_assigned, curriculum_period_lectures, assign)) {
                event_domain.push_back(assign);
            }
        }
    }
    
    return event_domain;
}

bool backtrack_assign(int index, Individual& ind, const Faculty& faculty, vector<EventAssignment>& assignments, vector<vector<bool>>& room_occupancy, vector<vector<bool>>& course_period_assigned, vector<vector<int>>& curriculum_period_lectures, Domain& domain) {
    if (index == ind.chromosome.size()) return true;
    int event_id = ind.chromosome[index];

    // Generate domain for current event if not already generated
    if (domain[event_id].empty()) {
        domain[event_id] = generate_event_domain(event_id, faculty, room_occupancy, course_period_assigned, curriculum_period_lectures);
        shuffle(domain[event_id].begin(), domain[event_id].end(), default_random_engine(rand()));
    }
    
    for (const auto& chosen: domain[event_id]) {
        assignments.push_back(chosen);
        
        room_occupancy[chosen.timeslot][chosen.room_id] = true;
        course_period_assigned[chosen.course_id][chosen.timeslot] = true;

        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(chosen.course_id, g)) {
                curriculum_period_lectures[g][chosen.timeslot]++;
            }
        }

        // Forward Checking: Update domain of future events
        unordered_map<int, vector<EventAssignment>> removed; // backup
        bool valid = true;
        for (int i = index + 1; i < ind.chromosome.size(); ++i) {
            int next_event = ind.chromosome[i];
            
            // Generate domain for next_event if it doesn't exist
            if (domain[next_event].empty()) {
                domain[next_event] = generate_event_domain(next_event, faculty, room_occupancy, course_period_assigned, curriculum_period_lectures);
            }
            
            vector<EventAssignment>& next_domain = domain[next_event];
            vector<EventAssignment> new_domain;

            for (const auto& assign : next_domain) {
                if (is_feasible(faculty, room_occupancy, course_period_assigned, curriculum_period_lectures, assign)) {
                    new_domain.push_back(assign);
                }
            }

            if (new_domain.empty()) {
                valid = false;
                break;
            }

            removed[next_event] = std::move(next_domain); // backup old domain
            domain[next_event] = std::move(new_domain);   // update domain
        }
        
        if (valid && backtrack_assign(index + 1, ind, faculty, assignments, room_occupancy, course_period_assigned, curriculum_period_lectures, domain)) {
            return true;
        }

        assignments.pop_back();
        room_occupancy[chosen.timeslot][chosen.room_id] = false;
        course_period_assigned[chosen.course_id][chosen.timeslot] = false;

        for (unsigned g = 0; g < faculty.Curricula(); ++g) {
            if (faculty.CurriculumMember(chosen.course_id, g)) {
                curriculum_period_lectures[g][chosen.timeslot]--;
            }
        }

        // Restore removed domains
        for (const auto& [eid, old_domain] : removed) {
            domain[eid] = old_domain;
        }
    }
    return false;
}

// Clean version with pre-initialization
vector<EventAssignment> decode_individual(Individual& ind, const Faculty& faculty) {
    vector<EventAssignment> assignments;
    int total_courses = faculty.Courses();
    int total_periods = faculty.Periods();
    int total_rooms = faculty.Rooms();
    int total_curricula = faculty.Curricula();

    // Tracking structures
    vector<vector<bool>> room_occupancy(total_periods, vector<bool>(total_rooms + 1, false));
    vector<vector<bool>> course_period_assigned(total_courses, vector<bool>(total_periods, false));
    vector<vector<int>> curriculum_period_lectures(total_curricula, vector<int>(total_periods, 0));

    Domain domain;
    
    // Pre-initialize domains for ALL events using initial empty state
    for (int event_id : ind.chromosome) {
        if (domain[event_id].empty()) {
            domain[event_id] = generate_event_domain(event_id, faculty, room_occupancy, course_period_assigned, curriculum_period_lectures);
        }
    }

    if (!backtrack_assign(0, ind, faculty, assignments, room_occupancy, course_period_assigned, curriculum_period_lectures, domain)) {
        cerr << "Failed to find valid full assignment for individual!\n";
    }

    return assignments;
}

pair<int, vector<EventAssignment>> evaluate_fitness(Individual& ind, const Faculty& faculty) {
    auto assignments = decode_individual(ind, faculty);

    int n_courses = faculty.Courses();
    int n_periods = faculty.Periods();
    int n_curricula = faculty.Curricula();

    vector<set<int>> course_rooms(n_courses);       // for Room Stability
    vector<set<int>> course_days(n_courses);        // for Min Working Days
    vector<vector<int>> curriculum_periods(n_curricula, vector<int>(n_periods, 0));  // for Curriculum Compactness

    ind.pen.reset();  // Reset penalties before calculating

    for (const auto& a : assignments) {
        if (a.timeslot == -1 || a.room_id == -1) continue;

        int n_students = faculty.CourseVector(a.course_id).Students();
        int cap = faculty.RoomVector(a.room_id).Capacity();
        if (n_students > cap) {
            ind.pen.room_capacity += (n_students - cap);  // Room Capacity violation
        }

        course_rooms[a.course_id].insert(a.room_id);  // Room Stability
        int day = a.timeslot / faculty.PeriodsPerDay();
        course_days[a.course_id].insert(day);  // Min Working Days

        for (int g = 0; g < n_curricula; ++g) {
            if (faculty.CurriculumMember(a.course_id, g)) {
                curriculum_periods[g][a.timeslot]++;
            }
        }
    }

    for (int c = 0; c < n_courses; ++c) {
        if (course_rooms[c].size() > 1) {
            ind.pen.room_stability += static_cast<int>(course_rooms[c].size()) - 1;  // Room Stability violation
        }

        int required_days = faculty.CourseVector(c).MinWorkingDays();
        int actual_days = static_cast<int>(course_days[c].size());
        if (actual_days < required_days) {
            ind.pen.min_working_days += 5 * (required_days - actual_days);  // Min Working Days violation
        }
    }

    int ppd = faculty.PeriodsPerDay(); // periods per day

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


    return { ind.pen.total(), assignments };
}

// --- Crossover ---
Individual order_crossover(const Individual& p1, const Individual& p2, double crossover_rate) {
    if ((rand() / (double)RAND_MAX) < crossover_rate) {
        int size = p1.chromosome.size();
        Individual child;
        child.chromosome.resize(size, -1);

        // Random subsequence from parent 1
        int start = rand() % size;
        int end = rand() % size;
        if (start > end) swap(start, end);

        set<int> genes;
        for (int i = start; i <= end; ++i) {
            child.chromosome[i] = p1.chromosome[i];
            genes.insert(p1.chromosome[i]);
        }

        // Fill remaining positions from parent 2
        int j = 0;
        for (int i = 0; i < size; ++i) {
            if (child.chromosome[i] == -1) {
                while (genes.count(p2.chromosome[j])) j++;
                child.chromosome[i] = p2.chromosome[j++];
            }
        }

        return child;
    }
    else {
        // No crossover, return a copy of parent 1
        return p1;
    }
}

// --- Mutation ---
void swap_mutation(Individual& ind, double mutation_rate = 0.1) {
    int size = ind.chromosome.size();
    for (int i = 0; i < size; ++i) {
        if ((rand() / (double)RAND_MAX) < mutation_rate) {
            int j = rand() % size;
            swap(ind.chromosome[i], ind.chromosome[j]);
        }
    }
}

// --- Selection (Tournament) ---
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
        cerr << "Usage: " << argv[0] << " <input_file>" << endl;
        return 1;
    }

    Faculty faculty(argv[1]);

    const int POP_SIZE = 30;
    const int MAX_GENERATIONS = 100;
    const double CROSSOVER_RATE = 0.8;
    const double MUTATION_RATE = 0.1;
    const int ELITISM_COUNT = 3;

    vector<Individual> population(POP_SIZE);

    // Initialize population
    for (auto& ind : population) {
        ind = gen_random_individual(faculty);
        tie(ind.fitness, ind.assignments) = evaluate_fitness(ind, faculty);
    }

    sort(population.begin(), population.end()); // Best first

    Individual best_overall = population[0];

    for (int gen = 0; gen < MAX_GENERATIONS; ++gen) {
        vector<Individual> new_population;

        for (int i = 0; i < ELITISM_COUNT; ++i) {
            new_population.push_back(population[i]);
        }

        // Generate rest of the population
        while (new_population.size() < POP_SIZE) {
            Individual parent1 = tournament_selection(population);
            Individual parent2 = tournament_selection(population);

            Individual child = order_crossover(parent1, parent2, CROSSOVER_RATE);
            swap_mutation(child, MUTATION_RATE);
            tie(child.fitness, child.assignments) = evaluate_fitness(child, faculty);

            new_population.push_back(child);
        }

        population = std::move(new_population);
        sort(population.begin(), population.end());

        if (population[0].fitness < best_overall.fitness) {
            best_overall = population[0];
        }

        // Print progress
        cout << "Generation " << gen + 1 << ": Best fitness in this gen = " << population[0].fitness << endl;
    }

    cout << "\nBest solution found throughout generations:\nFitness: " << best_overall.fitness << endl;

    ofstream outfile("output/my_sol00.out");
    if (!outfile) {
        cerr << "Failed to open output file.\n";
        return 1;
    }

    best_overall.printPen();

    // auto final_assignments = decode_individual(best_overall, faculty);
    for (const auto& a : best_overall.assignments) {
        int day = a.timeslot / faculty.PeriodsPerDay();
        int day_period = a.timeslot % faculty.PeriodsPerDay();
        outfile << faculty.CourseVector(a.course_id).Name() << " " << faculty.RoomVector(a.room_id).Name() << " " << day << " " << day_period << "\n";
    }

    outfile.close();

    return 0;
}