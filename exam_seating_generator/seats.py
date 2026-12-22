"""Choose which seats a room uses. The caller supplies a seeded generator."""

from __future__ import annotations

import random

from .models import Room, parse_seat, seat_code

Place = tuple[int, int]  # One-based row and zero-based column.


def select_seats(room: Room, rng: random.Random) -> list[str]:
    policies = {
        "front_first": front_first,
        "spread": spread,
        "gaps": keep_gaps,
        "random": lambda room, rng: rng.sample(room.available_seats, room.student_count),
    }
    selected = policies[room.seating_policy](room, rng)
    if room.seating_policy != "random":
        rng.shuffle(selected)
    return selected


def least_loaded_seat(room: Room, seats: list[str], taken: list[str], rng: random.Random) -> str:
    """Pick a seat of one row in the table block with the fewest students in that row."""
    row = parse_seat(seats[0])[0]
    loads = {room.block(parse_seat(s)[1]): 0 for s in seats}
    for s in taken:
        r, c = parse_seat(s)
        if r == row and room.block(c) in loads:
            loads[room.block(c)] += 1
    minimum = min(loads.values())
    return rng.choice([s for s in seats if loads[room.block(parse_seat(s)[1])] == minimum])


def front_first(room: Room, rng: random.Random) -> list[str]:
    """Fill whole rows from the board, then share the last row across the table blocks."""
    selected: list[str] = []
    for row in range(1, room.rows + 1):
        seats = [s for s in room.available_seats if parse_seat(s)[0] == row]
        needed = room.student_count - len(selected)
        if len(seats) <= needed:
            selected.extend(seats)
            continue
        for _ in range(needed):
            seat = least_loaded_seat(room, seats, selected, rng)
            selected.append(seat)
            seats.remove(seat)
        break
    return selected


def spread(room: Room, rng: random.Random) -> list[str]:
    """Balance students across the rows and table blocks, without looking at neighbours."""
    remaining = room.available_seats
    selected: list[str] = []
    while len(selected) < room.student_count:
        rows = {parse_seat(s)[0] for s in remaining}
        loads = {r: sum(parse_seat(s)[0] == r for s in selected) for r in rows}
        minimum = min(loads.values())
        row = rng.choice(sorted(r for r in rows if loads[r] == minimum))
        seats = [s for s in remaining if parse_seat(s)[0] == row]
        seat = least_loaded_seat(room, seats, selected, rng)
        selected.append(seat)
        remaining.remove(seat)
    return selected


def runs(room: Room) -> list[list[Place]]:
    """Unbroken stretches of usable seats: one row, one table block, nothing blocked."""
    result: list[list[Place]] = []
    for place in map(parse_seat, room.available_seats):
        row, col = place
        if result and result[-1][-1] == (row, col - 1) and room.block(col) == room.block(col - 1):
            result[-1].append(place)
        else:
            result.append([place])
    return result


def side_pairs(length: int, count: int) -> int:
    """The fewest side-by-side pairs when this many students share one stretch of seats."""
    return max(0, 2 * count - length - 1)


def gap_pattern(length: int, count: int, rng: random.Random) -> list[int]:
    """Random positions in one stretch that keep side-by-side pairs to that minimum."""
    empty = length - count
    if count <= empty + 1:
        # Choose freely among the spare positions, then push students apart by one.
        chosen = sorted(rng.sample(range(empty + 1), count))
        return [position + i for i, position in enumerate(chosen)]
    # Too full: every empty seat has to separate two groups of students.
    gaps = {cut + i + 1 for i, cut in enumerate(sorted(rng.sample(range(count - 1), empty)))}
    return [position for position in range(length) if position not in gaps]


def lined_up(place: Place, taken: set[Place]) -> int:
    """Cost of neighbours in the rows in front and behind; straight lines count most."""
    row, col = place
    return sum(
        10 * ((other, col) in taken) + ((other, col - 1) in taken) + ((other, col + 1) in taken)
        for other in (row - 1, row + 1)
    )


def crowding(room: Room, place: Place, taken: set[Place]) -> int:
    row, col = place
    beside = sum(
        (row, near) in taken and room.block(near) == room.block(col) for near in (col - 1, col + 1)
    )
    return 100 * beside + lined_up(place, taken)


def keep_gaps(room: Room, rng: random.Random) -> list[str]:
    """Leave empty seats between students, side by side first, then in front and behind.

    The number of side-by-side pairs is the smallest the room allows. Seats directly in
    front or behind, then diagonal ones, are avoided as far as a short search can.
    """
    stretches = runs(room)
    counts = [0] * len(stretches)
    for _ in range(room.student_count):

        def cost(i: int) -> tuple[int, float]:
            length, count = len(stretches[i]), counts[i]
            added = side_pairs(length, count + 1) - side_pairs(length, count)
            return added, (count + 1) / length

        options = [i for i, stretch in enumerate(stretches) if counts[i] < len(stretch)]
        best = min(map(cost, options))
        counts[rng.choice([i for i in options if cost(i) == best])] += 1

    def arrangement(i: int) -> set[Place]:
        return {stretches[i][p] for p in gap_pattern(len(stretches[i]), counts[i], rng)}

    placed = [arrangement(i) for i in range(len(stretches))]
    taken = set().union(*placed)

    # Rearrange one stretch at a time while that moves students out of line.
    for _ in range(6):
        for i in range(len(stretches)):
            taken -= placed[i]
            candidates = [placed[i], *(arrangement(i) for _ in range(12))]
            placed[i] = min(candidates, key=lambda places: sum(lined_up(p, taken) for p in places))
            taken |= placed[i]

    # Then move single students to a better free seat anywhere in the room.
    free = set(map(parse_seat, room.available_seats)) - taken
    for _ in range(6):
        moved = False
        for place in sorted(taken, key=lambda place: (-crowding(room, place, taken), place)):
            taken.remove(place)
            better = min(
                free, key=lambda other: (crowding(room, other, taken), other), default=place
            )
            if crowding(room, better, taken) < crowding(room, place, taken):
                free.remove(better)
                free.add(place)
                place = better
                moved = True
            taken.add(place)
        if not moved:
            break
    return [seat_code(*place) for place in sorted(taken)]


def extra_seat(room: Room, taken: list[str], rng: random.Random) -> str:
    """Choose a seat for one more student, the way the room was filled in the first place."""
    free = [s for s in room.available_seats if s not in set(taken)]
    if room.seating_policy == "random":
        return rng.choice(free)
    if room.seating_policy == "gaps":
        crowds = {s: crowding(room, parse_seat(s), set(map(parse_seat, taken))) for s in free}
        return rng.choice([s for s in free if crowds[s] == min(crowds.values())])
    rows = {parse_seat(s)[0]: 0 for s in free}
    if room.seating_policy == "spread":
        for seat in taken:
            if (row := parse_seat(seat)[0]) in rows:
                rows[row] += 1
    row = min(rows, key=lambda row: (rows[row], row))
    return least_loaded_seat(room, [s for s in free if parse_seat(s)[0] == row], taken, rng)
