def check_hard_feasible(faculty, events, assign):
    # H1: All events must be assigned
    all_event_ids = {eid for eid, _, _ in events}
    if set(assign.keys()) != all_event_ids:
        return False
    
    # H1: All must have valid assignments
    for eid, (p, r) in assign.items():
        if p < 0 or r < 1:
            return False
    
    # H1: Course lecture counts
    course_lecture_count = {}
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        course_lecture_count.setdefault(c, 0)
        course_lecture_count[c] += 1
    
    for c in range(faculty.Courses()):
        if course_lecture_count.get(c, 0) != faculty.CourseVector(c).lectures:
            return False
    
    # H2: Room occupation - no two events in same (period, room)
    room_occupation = set()
    for eid, (p, r) in assign.items():
        key = (p, r)
        if key in room_occupation:
            return False
        room_occupation.add(key)
    
    # H3: Check same course AND conflicts
    period_courses = {}  # period -> list of (course, event_id)
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        period_courses.setdefault(p, []).append((c, eid))
    
    for p, course_event_list in period_courses.items():
        # Extract just courses for easier checking
        courses = [c for c, _ in course_event_list]
        
        # Check 1: No duplicate courses (same course, different lectures)
        if len(courses) != len(set(courses)):
            # Same course appears multiple times in this period!
            return False
        
        # Check 2: No conflicting courses (teacher/curriculum conflicts)
        for i in range(len(courses)):
            for j in range(i + 1, len(courses)):
                if faculty.Conflict(courses[i], courses[j]):
                    return False
    
    # H4: Availability
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        if not faculty.Available(c, p):
            return False
    
    return True

def evaluate_solution(faculty, events, assign):
    ppd = faculty.PeriodsPerDay()
    P = faculty.Periods()
    G = faculty.Curricula()
    S1 = S2 = S3 = S4 = 0
    course_room_count = [set() for _ in range(faculty.Courses())]
    course_day_count = [set() for _ in range(faculty.Courses())]
    u = [[0]*P for _ in range(G)]

    for eid, (p, r) in assign.items():
        c = events[eid][1]
        students = faculty.CourseVector(c).students
        cap = faculty.RoomVector(r).capacity
        S1 += max(0, students - cap)
        course_room_count[c].add(r)
        course_day_count[c].add(p // ppd)
        for g in range(G):
            if faculty.curriculum_member(c, g):
                u[g][p] = 1

    S2 = sum(max(0, len(cr) - 1) for cr in course_room_count)

    for c in range(faculty.Courses()):
        min_days = faculty.CourseVector(c).min_working_days
        S3 += max(0, min_days - len(course_day_count[c]))

    for g in range(G):
        for p in range(P):
            if u[g][p]:
                day = p // ppd
                ds, de = day * ppd, day * ppd + ppd - 1
                left = u[g][p-1] if p > ds else 0
                right = u[g][p+1] if p < de else 0
                if not left and not right:
                    S4 += 1

    # weights from faculty (fall back to typical ITC values)
    W1 = getattr(faculty, "ROOM_CAPACITY_COST", 1)
    W2 = getattr(faculty, "ROOM_STABILITY_COST", 1)
    W3 = getattr(faculty, "MIN_WORKING_DAYS_COST", 5)
    W4 = getattr(faculty, "CURRICULUM_COMPACTNESS_COST", 2)
    total = W1 * S1 + W2 * S2 + W3 * S3 + W4 * S4
    return total, (S1, S2, S3, S4)

def check_feasible_all(faculty, events, assign):
    occ = set()
    for eid, (p, r) in assign.items():
        c = events[eid][1]
        if not faculty.Available(c, p): return False
        if (p, r) in occ: return False
        occ.add((p, r))
    # conflicts (teacher + curricula)
    for e1, (p1, _) in assign.items():
        c1 = events[e1][1]
        for e2, (p2, _) in assign.items():
            if e1 == e2: continue
            c2 = events[e2][1]
            if p1 == p2 and faculty.Conflict(c1, c2):
                return False
    return True
