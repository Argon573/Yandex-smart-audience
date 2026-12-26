"""Starter classrooms sharing an equipment template, never mutable state."""

DEFAULT_CLASSROOM_ID = "9f1b6a2e-0000-4000-8000-000000000001"
SECOND_CLASSROOM_ID = "9f1b6a2e-0000-4000-8000-000000000002"

#: Built-in rooms seeded into the persistent catalog on startup.
STARTER_CLASSROOMS = {
    DEFAULT_CLASSROOM_ID: "Аудитория 301",
    SECOND_CLASSROOM_ID: "Аудитория 302",
}
STARTER_CLASSROOM_IDS = frozenset(STARTER_CLASSROOMS)

# Compatibility name for callers that only need the seeded rooms.
CLASSROOM_NAMES = STARTER_CLASSROOMS
