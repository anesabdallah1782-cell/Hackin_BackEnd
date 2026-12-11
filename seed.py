"""Populate the database with sample campaigns, citizens, registrations and points.

Usage:
    python seed.py            # refuses to run if users already exist
    python seed.py --reset    # wipes all tables first

Past events from previous months are written directly to the ledger with their
historical dates (so all-time and monthly leaderboards differ); recent and
upcoming activity goes through the real services (registration + attendance).
"""

import argparse
import asyncio
import random
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text, update

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.core.time import current_month_start, utcnow
from app.models import (
    ActivityType,
    EnvironmentalEvent,
    EventRegistration,
    EventStatus,
    PointsSourceType,
    PointsTransaction,
    RegistrationStatus,
    User,
    UserRole,
)
from app.schemas.registration import VerifyAttendanceRequest
from app.services.attendance_service import verify_attendance
from app.services.registration_service import register_for_event

TZ = ZoneInfo(settings.APP_TIMEZONE)
ADMIN_PASSWORD = "Admin@2026"
CITIZEN_PASSWORD = "Citizen@2026"

ADMINS = [
    ("Green DZ Admin", "admin@example.com", "Algiers"),
    ("Oran Campaigns Organizer", "organizer.oran@example.com", "Oran"),
]

CITIZENS = [
    ("Yacine Benali", "Algiers", "Bab El Oued"),
    ("Amina Haddad", "Algiers", "Hussein Dey"),
    ("Karim Bouzid", "Algiers", "El Biar"),
    ("Sara Belkacem", "Algiers", "Kouba"),
    ("Mohamed Amine Cherif", "Algiers", "Bir Mourad Raïs"),
    ("Lina Mansouri", "Oran", "Es Senia"),
    ("Rayan Djebbar", "Oran", "Bir El Djir"),
    ("Nour El Houda Saidi", "Oran", "Oran"),
    ("Walid Hamidi", "Oran", "Aïn El Turck"),
    ("Meriem Touati", "Constantine", "El Khroub"),
    ("Anis Kaci", "Constantine", "Constantine"),
    ("Hadjer Meziane", "Constantine", "Ali Mendjeli"),
    ("Sofiane Boukhalfa", "Blida", "Boufarik"),
    ("Imene Amrani", "Blida", "Blida"),
    ("Islam Zerrouki", "Blida", "Ouled Yaïch"),
    ("Chaima Benyahia", "Tizi Ouzou", "Tizi Ouzou"),
    ("Massinissa Ouali", "Tizi Ouzou", "Azazga"),
    ("Racha Brahimi", "Béjaïa", "Béjaïa"),
    ("Bilal Rahmani", "Sétif", "Sétif"),
    ("Asma Guerfi", "Annaba", "Annaba"),
    ("Youcef Ferhat", "Tlemcen", "Tlemcen"),
    ("Khadidja Larbi", "Boumerdès", "Boumerdès"),
    ("Abdelkader Slimani", "Oran", "Arzew"),
    ("Ines Bouaziz", "Algiers", "Dely Ibrahim"),
]

TREES = ["Saplings (Aleppo pine, carob, cork oak)", "Shovels & hoes", "Gloves", "Drinking water"]
TREES_BRING = ["Water bottle", "Hat / cap", "Closed shoes", "Sunscreen"]
CLEAN = ["Garbage bags", "Gloves", "Litter pickers", "Sorting bins (plastic / glass / other)"]
CLEAN_BRING = ["Water bottle", "Hat / cap", "Comfortable clothes"]

# (days_from_today, kind, title, wilaya, commune, address, lat, lng, max, points, extra)
# Coordinates are approximate locations of the named sites.
EVENTS = [
    # --- upcoming -----------------------------------------------------------
    (
        3,
        "C",
        "Nettoyage de la plage des Sablettes",
        "Algiers",
        "Hussein Dey",
        "Promenade des Sablettes",
        36.7376,
        3.0838,
        80,
        30,
        {},
    ),
    (
        5,
        "T",
        "Reboisement de la forêt de Baïnem",
        "Algiers",
        "Hammamet",
        "Forêt de Baïnem, entrée principale",
        36.8020,
        2.9640,
        60,
        50,
        {},
    ),
    (
        10,
        "C",
        "Cleanup around the Jardin d'Essai",
        "Algiers",
        "Belouizdad",
        "Rue Hassiba Ben Bouali, El Hamma",
        36.7477,
        3.0742,
        5,
        25,
        {"fill": True},
    ),
    (7, "T", "Plantation au mont Murdjadjo", "Oran", "Oran", "Route de Santa Cruz", 35.7095, -0.6600, 100, 70, {}),
    (
        12,
        "C",
        "Nettoyage de la plage d'Aïn El Turck",
        "Oran",
        "Aïn El Turck",
        "Plage principale",
        35.7440,
        -0.7720,
        70,
        30,
        {},
    ),
    (
        9,
        "T",
        "Djebel El Ouahch reforestation",
        "Constantine",
        "Constantine",
        "Forêt de Djebel El Ouahch",
        36.3870,
        6.6680,
        50,
        60,
        {},
    ),
    (
        15,
        "C",
        "Rhumel river banks cleanup",
        "Constantine",
        "Constantine",
        "Berges du Rhumel",
        36.3650,
        6.6110,
        40,
        35,
        {},
    ),
    (
        20,
        "T",
        "Cedar planting in Chréa National Park",
        "Blida",
        "Chréa",
        "Parc National de Chréa",
        36.4270,
        2.8780,
        45,
        80,
        {},
    ),
    (6, "C", "Oued Sidi El Kebir cleanup", "Blida", "Blida", "Oued Sidi El Kebir", 36.4800, 2.8300, 35, 30, {}),
    (
        25,
        "T",
        "Yakouren forest planting day",
        "Tizi Ouzou",
        "Yakouren",
        "Forêt de Yakouren",
        36.7370,
        4.4330,
        40,
        60,
        {},
    ),
    (14, "C", "Plage Boulimat cleanup", "Béjaïa", "Béjaïa", "Plage de Boulimat", 36.8124, 4.9776, 50, 30, {}),
    (
        30,
        "T",
        "Lalla Setti plateau tree planting",
        "Tlemcen",
        "Tlemcen",
        "Plateau de Lalla Setti",
        34.8730,
        -1.3170,
        60,
        55,
        {},
    ),
    (
        18,
        "C",
        "Plage Rizzi Amor cleanup",
        "Annaba",
        "Annaba",
        "Plage Rizzi Amor",
        36.9230,
        7.7690,
        40,
        30,
        {"cancel": "Storm warning"},
    ),
    # --- recent past (verified through the attendance service) -------------
    (
        -3,
        "T",
        "Bois des Arcades planting",
        "Algiers",
        "El Madania",
        "Bois des Arcades, Riadh El Feth",
        36.7456,
        3.0700,
        40,
        50,
        {},
    ),
    (-2, "C", "Corniche oranaise cleanup", "Oran", "Oran", "Front de mer", 35.7080, -0.6330, 40, 30, {}),
    (
        -4,
        "T",
        "Blida olive & carob planting",
        "Blida",
        "Boufarik",
        "Ferme pilote, Boufarik",
        36.5750,
        2.9110,
        30,
        45,
        {},
    ),
    # --- previous months (historical ledger) --------------------------------
    (
        -40,
        "T",
        "Autumn reforestation in Constantine",
        "Constantine",
        "El Khroub",
        "Forêt de Chettaba",
        36.3300,
        6.5200,
        40,
        60,
        {},
    ),
    (
        -50,
        "C",
        "Bab El Oued seafront cleanup",
        "Algiers",
        "Bab El Oued",
        "Front de mer Kettani",
        36.7930,
        3.0480,
        50,
        30,
        {},
    ),
    (
        -65,
        "T",
        "Sétif urban tree planting",
        "Sétif",
        "Sétif",
        "Parc d'attractions de Sétif",
        36.1900,
        5.4100,
        30,
        50,
        {},
    ),
    (-35, "C", "Boumerdès beach cleanup", "Boumerdès", "Boumerdès", "Plage centrale", 36.7660, 3.4770, 40, 30, {}),
]


def _slug(name: str) -> str:
    return ".".join(name.lower().replace("é", "e").replace("ï", "i").split())


def _event_times(days: int) -> tuple[datetime, datetime]:
    day = (utcnow().astimezone(TZ) + timedelta(days=days)).date()
    start = datetime.combine(day, time(8, 0), tzinfo=TZ)
    return start, start + timedelta(hours=4)


def _pick_attendees(rng: random.Random, citizens: list[User], wilaya: str, k: int) -> list[User]:
    local = [c for c in citizens if c.wilaya == wilaya]
    others = [c for c in citizens if c.wilaya != wilaya]
    rng.shuffle(others)
    return (local + others)[:k]


async def _reset(session) -> None:
    await session.execute(
        text("TRUNCATE points_transactions, event_registrations, environmental_events, users RESTART IDENTITY CASCADE")
    )
    await session.commit()


async def seed(reset: bool) -> None:
    rng = random.Random(2026)
    async with SessionLocal() as session:
        if reset:
            await _reset(session)
        if await session.scalar(select(func.count()).select_from(User)):
            raise SystemExit("Database already contains users. Re-run with --reset to wipe and reseed.")

        admin_hash, citizen_hash = hash_password(ADMIN_PASSWORD), hash_password(CITIZEN_PASSWORD)
        admins = [
            User(full_name=n, email=e, password_hash=admin_hash, role=UserRole.PLATFORM_ADMIN, wilaya=w)
            for n, e, w in ADMINS
        ]
        citizens = [
            User(
                full_name=name,
                email=f"{_slug(name)}@example.com",
                phone=f"+2135{50000000 + i * 1371:08d}",
                password_hash=citizen_hash,
                role=UserRole.CITIZEN,
                wilaya=wilaya,
                commune=commune,
            )
            for i, (name, wilaya, commune) in enumerate(CITIZENS)
        ]
        session.add_all(admins + citizens)
        await session.commit()
        admin = admins[0]

        now = utcnow()
        month_start = datetime.combine(current_month_start(now), time(0), tzinfo=TZ)
        created: list[tuple[EnvironmentalEvent, dict, int]] = []
        for days, kind, title, wilaya, commune, address, lat, lng, cap, pts, extra in EVENTS:
            start, end = _event_times(days)
            is_tree = kind == "T"
            event = EnvironmentalEvent(
                created_by_admin_id=admins[1].id if wilaya == "Oran" else admin.id,
                title=title,
                description=(
                    f"{'Tree planting (التشجير)' if is_tree else 'Cleanup drive (التنظيف)'} campaign in {commune}, "
                    f"{wilaya}. Join fellow citizens to make our environment greener and cleaner."
                ),
                activity_type=ActivityType.TREE_PLANTING if is_tree else ActivityType.CLEANUP,
                wilaya=wilaya,
                commune=commune,
                address=address,
                latitude=lat,
                longitude=lng,
                start_at=start,
                end_at=end,
                max_participants=cap,
                points_reward=pts,
                provided_supplies=TREES if is_tree else CLEAN,
                required_items=TREES_BRING if is_tree else CLEAN_BRING,
                status=EventStatus.UPCOMING if days > 0 else EventStatus.COMPLETED,
            )
            session.add(event)
            created.append((event, extra, days))
        await session.commit()

        for event, extra, days in created:
            if days > 0:
                # Upcoming: real registrations through the capacity-safe service.
                k = event.max_participants if extra.get("fill") else rng.randint(4, 12)
                for citizen in _pick_attendees(rng, citizens, event.wilaya, k):
                    await register_for_event(session, event.id, citizen)
                if extra.get("cancel"):
                    event.status = EventStatus.CANCELLED
                    event.cancellation_reason = extra["cancel"]
                    event.cancelled_at = now
                    await session.execute(
                        update(EventRegistration)
                        .where(EventRegistration.event_id == event.id)
                        .values(status=RegistrationStatus.CANCELLED, cancelled_at=now)
                    )
                    await session.commit()
                continue

            # Past events: registrations, then attendance (with some no-shows).
            people = _pick_attendees(rng, citizens, event.wilaya, rng.randint(8, 16))
            for c in people:
                session.add(
                    EventRegistration(
                        event_id=event.id,
                        citizen_id=c.id,
                        status=RegistrationStatus.REGISTERED,
                        registered_at=event.start_at - timedelta(days=rng.randint(2, 10)),
                    )
                )
            await session.commit()
            attended = [c for c in people if rng.random() < 0.8]
            no_shows = [c for c in people if c not in attended]

            if event.start_at >= month_start:
                await verify_attendance(
                    session,
                    event.id,
                    admin,
                    VerifyAttendanceRequest(
                        user_ids=[c.id for c in attended], no_show_user_ids=[c.id for c in no_shows]
                    ),
                )
            else:
                # Historical month: mirror the attendance service but keep the original dates.
                verified_at = event.end_at + timedelta(hours=1)
                for c in people:
                    await session.execute(
                        update(EventRegistration)
                        .where(EventRegistration.event_id == event.id, EventRegistration.citizen_id == c.id)
                        .values(
                            status=RegistrationStatus.ATTENDED_VERIFIED
                            if c in attended
                            else RegistrationStatus.NO_SHOW,
                            verified_by=admin.id,
                            verified_at=verified_at,
                        )
                    )
                for c in attended:
                    session.add(
                        PointsTransaction(
                            id=uuid.uuid4(),
                            user_id=c.id,
                            event_id=event.id,
                            points_delta=event.points_reward,
                            source_type=PointsSourceType.EVENT_ATTENDANCE,
                            verified_by=admin.id,
                            created_at=verified_at,
                        )
                    )
                await session.execute(
                    update(User)
                    .where(User.id.in_([c.id for c in attended]))
                    .values(total_points=User.total_points + event.points_reward)
                )
                await session.commit()

        top = (
            await session.execute(
                select(User.full_name, User.wilaya, User.total_points, User.monthly_points)
                .where(User.role == UserRole.CITIZEN)
                .order_by(User.total_points.desc())
                .limit(5)
            )
        ).all()

    await engine.dispose()
    print(f"Seeded {len(admins)} admins, {len(citizens)} citizens, {len(EVENTS)} events.")
    print(f"  Admin login:   {ADMINS[0][1]} / {ADMIN_PASSWORD}")
    print(f"  Citizen login: {_slug(CITIZENS[0][0])}@example.com / {CITIZEN_PASSWORD}")
    print("  Top citizens (all-time):")
    for name, wilaya, total, monthly in top:
        print(f"    {name:<24} {wilaya:<12} total={total:<4} monthly(raw)={monthly}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="truncate all tables before seeding")
    asyncio.run(seed(parser.parse_args().reset))
