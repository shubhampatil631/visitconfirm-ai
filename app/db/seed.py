from datetime import date, timedelta

from app.db.mongo import get_db
from app.db.postgres import get_conn, init_db

TECHNICIANS = [
    ("Amit", "+919000000001"),
    ("Ravi", "+919000000002"),
    ("Sanjay", "+919000000003"),
]

# First 10 have booked visits for tomorrow; last 4 are on the waiting list.
CUSTOMERS = [
    ("Rohan Sharma", "+919100000001", "12 MG Road, Pune"),
    ("Priya Nair", "+919100000002", "45 Indiranagar, Bengaluru"),
    ("Vikram Verma", "+919100000003", "8 Banjara Hills, Hyderabad"),
    ("Ananya Iyer", "+919100000004", "23 Adyar, Chennai"),
    ("Karan Mehta", "+919100000005", "91 Bandra West, Mumbai"),
    ("Neha Gupta", "+919100000006", "14 Civil Lines, Jaipur"),
    ("Arjun Reddy", "+919100000007", "30 Jubilee Hills, Hyderabad"),
    ("Meera Joshi", "+919100000008", "56 Kothrud, Pune"),
    ("Siddharth Rao", "+919100000009", "7 Koramangala, Bengaluru"),
    ("Kavita Desai", "+919100000010", "19 Navrangpura, Ahmedabad"),
    ("Deepak Kumar", "+919100000011", "44 Saket, Delhi"),
    ("Pooja Singh", "+919100000012", "11 Gomti Nagar, Lucknow"),
    ("Rahul Kulkarni", "+919100000013", "63 Shivajinagar, Pune"),
    ("Sneha Patel", "+919100000014", "27 Satellite, Ahmedabad"),
]

# 3 bookings in 14-16 fill all 3 technicians for that slot (needed for test case 5).
VISITS = [
    (0, "10-12", "AC"),
    (1, "10-12", "Washing Machine"),
    (2, "12-14", "Refrigerator"),
    (3, "12-14", "Microwave"),
    (4, "14-16", "AC"),
    (5, "14-16", "Water Purifier"),
    (6, "14-16", "Washing Machine"),
    (7, "16-18", "Refrigerator"),
    (8, "16-18", "AC"),
    (9, "16-18", "Geyser"),
]

WAITING_LIST = [
    (10, "10-12", "AC", 1),
    (11, "14-16", "Washing Machine", 2),
    (12, "12-14", "Refrigerator", 3),
    (13, "16-18", "Microwave", 4),
]


def seed() -> None:
    init_db()
    tomorrow = date.today() + timedelta(days=1)

    with get_conn() as conn:
        conn.execute(
            "TRUNCATE schedule, call_responses, waiting_list, visits, technicians, customers "
            "RESTART IDENTITY CASCADE;"
        )

        for name, phone in TECHNICIANS:
            conn.execute(
                "INSERT INTO technicians (name, phone) VALUES (%s, %s);",
                (name, phone),
            )

        customer_ids = []
        for name, phone, address in CUSTOMERS:
            row = conn.execute(
                "INSERT INTO customers (name, phone, address) VALUES (%s, %s, %s) RETURNING id;",
                (name, phone, address),
            ).fetchone()
            customer_ids.append(row["id"])

        for cust_idx, slot, appliance in VISITS:
            conn.execute(
                "INSERT INTO visits (customer_id, visit_date, slot, appliance) "
                "VALUES (%s, %s, %s, %s);",
                (customer_ids[cust_idx], tomorrow, slot, appliance),
            )

        for cust_idx, slot, appliance, pos in WAITING_LIST:
            conn.execute(
                "INSERT INTO waiting_list (customer_id, visit_date, preferred_slot, appliance, position) "
                "VALUES (%s, %s, %s, %s, %s);",
                (customer_ids[cust_idx], tomorrow, slot, appliance, pos),
            )

        conn.commit()

    # Clear MongoDB collections too so demos never show records from old runs.
    db = get_db()
    db.transcripts.delete_many({})
    db.extractions.delete_many({})
    db.decision_logs.delete_many({})

    print(
        f"Seeded {len(TECHNICIANS)} technicians, {len(CUSTOMERS)} customers, "
        f"{len(VISITS)} visits for {tomorrow}, and {len(WAITING_LIST)} waiting-list entries. "
        f"Cleared MongoDB collections."
    )


if __name__ == "__main__":
    seed()
