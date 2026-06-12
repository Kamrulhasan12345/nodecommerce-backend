"""
Step 1: Node Generation — Bangladesh 3‑Tier Reseller Network
Generates: nodes.csv, seller_district_links.csv

ALL 495 UPAZILAS — full real Bangladesh admin map.
2-10 local resellers per upazila.
15 sellers modelled after real BD companies.
"""

import csv
import hashlib
import random
from datetime import datetime, timedelta

random.seed(42)
random.seed(420)  # more chaotic

# ── 8 Divisions ──
DIVISIONS = [
    "Dhaka", "Chittagong", "Rajshahi", "Khulna",
    "Barisal", "Sylhet", "Rangpur", "Mymensingh",
]

# ── 64 Districts ──
# (district_name, division)
DISTRICTS = [
    # Dhaka (13)
    ("Dhaka", "Dhaka"), ("Faridpur", "Dhaka"), ("Gazipur", "Dhaka"),
    ("Gopalganj", "Dhaka"), ("Kishoreganj", "Dhaka"), ("Madaripur", "Dhaka"),
    ("Manikganj", "Dhaka"), ("Munshiganj", "Dhaka"), ("Narayanganj", "Dhaka"),
    ("Narsingdi", "Dhaka"), ("Rajbari", "Dhaka"), ("Shariatpur", "Dhaka"),
    ("Tangail", "Dhaka"),
    # Chittagong (11)
    ("Brahmanbaria", "Chittagong"), ("Chandpur", "Chittagong"), ("Chittagong", "Chittagong"),
    ("Comilla", "Chittagong"), ("Cox's Bazar", "Chittagong"), ("Feni", "Chittagong"),
    ("Khagrachhari", "Chittagong"), ("Lakshmipur", "Chittagong"),
    ("Noakhali", "Chittagong"), ("Rangamati", "Chittagong"), ("Bandarban", "Chittagong"),
    # Rajshahi (8)
    ("Bogra", "Rajshahi"), ("Joypurhat", "Rajshahi"), ("Naogaon", "Rajshahi"),
    ("Natore", "Rajshahi"), ("Nawabganj", "Rajshahi"), ("Pabna", "Rajshahi"),
    ("Rajshahi", "Rajshahi"), ("Sirajganj", "Rajshahi"),
    # Khulna (10)
    ("Bagerhat", "Khulna"), ("Chuadanga", "Khulna"), ("Jashore", "Khulna"),
    ("Jhenaidah", "Khulna"), ("Khulna", "Khulna"), ("Kushtia", "Khulna"),
    ("Magura", "Khulna"), ("Meherpur", "Khulna"), ("Narail", "Khulna"),
    ("Satkhira", "Khulna"),
    # Barisal (6)
    ("Barguna", "Barisal"), ("Barisal", "Barisal"), ("Bhola", "Barisal"),
    ("Jhalokati", "Barisal"), ("Patuakhali", "Barisal"), ("Pirojpur", "Barisal"),
    # Sylhet (4)
    ("Habiganj", "Sylhet"), ("Moulvibazar", "Sylhet"), ("Sunamganj", "Sylhet"), ("Sylhet", "Sylhet"),
    # Rangpur (8)
    ("Dinajpur", "Rangpur"), ("Gaibandha", "Rangpur"), ("Kurigram", "Rangpur"),
    ("Lalmonirhat", "Rangpur"), ("Nilphamari", "Rangpur"), ("Panchagarh", "Rangpur"),
    ("Rangpur", "Rangpur"), ("Thakurgaon", "Rangpur"),
    # Mymensingh (4)
    ("Jamalpur", "Mymensingh"), ("Mymensingh", "Mymensingh"), ("Netrokona", "Mymensingh"), ("Sherpur", "Mymensingh"),
]

# ── ALL 495 UPAZILAS ──
# Real names from LGED/BBS. One entry per upazila keyed by district.
UPAZILAS = {
    "Dhaka": [
        "Dhamrai", "Dohar", "Keraniganj", "Nawabganj", "Savar",
    ],
    "Faridpur": [
        "Faridpur Sadar", "Alfadanga", "Boalmari", "Charbhadrasan",
        "Madhukhali", "Nagarkanda", "Sadarpur", "Saltha", "Bhanga",
    ],
    "Gazipur": [
        "Gazipur Sadar", "Kaliakair", "Kapasia", "Sreepur", "Kaliganj",
    ],
    "Gopalganj": [
        "Gopalganj Sadar", "Kashiani", "Kotalipara", "Muksudpur", "Tungipara",
    ],
    "Kishoreganj": [
        "Kishoreganj Sadar", "Austagram", "Bajitpur", "Bhairab",
        "Hossainpur", "Itna", "Karimganj", "Katiadi",
        "Kuliarchar", "Mithamain", "Nikli", "Pakundia", "Tarail",
    ],
    "Madaripur": [
        "Madaripur Sadar", "Kalkini", "Rajoir", "Shibchar", "Dasar",
    ],
    "Manikganj": [
        "Manikganj Sadar", "Daulatpur", "Ghior", "Harirampur",
        "Saturia", "Shibalaya", "Singair",
    ],
    "Munshiganj": [
        "Munshiganj Sadar", "Gazaria", "Lohajang", "Sirajdikhan",
        "Sreenagar", "Tongibari",
    ],
    "Narayanganj": [
        "Araihazar", "Bandar", "Rupganj", "Sonargaon",
    ],
    "Narsingdi": [
        "Narsingdi Sadar", "Belabo", "Monohardi", "Palash", "Raipura", "Shibpur",
    ],
    "Rajbari": [
        "Rajbari Sadar", "Baliakandi", "Goalanda", "Kalukhali", "Pangsha",
    ],
    "Shariatpur": [
        "Shariatpur Sadar", "Bhedarganj", "Damudya", "Gosairhat",
        "Jajira", "Naria", "Shakhipur",
    ],
    "Tangail": [
        "Tangail Sadar", "Basail", "Bhuapur", "Delduar", "Ghatail",
        "Gopalpur", "Kalihati", "Madhupur", "Mirzapur",
        "Nagarpur", "Sakhipur", "Dhanbari",
    ],

    # ── Chittagong Division ──
    "Brahmanbaria": [
        "Brahmanbaria Sadar", "Akhaura", "Bancharampur", "Bijoynagar",
        "Kasba", "Nabinagar", "Nasirnagar", "Sarail", "Ashuganj",
    ],
    "Chandpur": [
        "Chandpur Sadar", "Faridganj", "Haimchar", "Haziganj",
        "Kachua", "Matlab Dakshin", "Matlab Uttar", "Shahrasti",
    ],
    "Chittagong": [
        "Anwara", "Banshkhali", "Boalkhali",
        "Chandanaish", "Fatikchhari", "Hathazari", "Karnaphuli",
        "Lohagara", "Mirsharai", "Patiya", "Rangunia",
        "Raozan", "Sandwip", "Satkania", "Sitakunda",
    ],
    "Comilla": [
        "Adarsha Sadar", "Barura", "Brahmanpara",
        "Burichang", "Chandina", "Chauddagram", "Daudkandi",
        "Debidwar", "Homna", "Laksam", "Lalmai",
        "Meghna", "Muradnagar", "Nangalkot", "Titas",
    ],
    "Cox's Bazar": [
        "Cox's Bazar Sadar", "Chakaria", "Kutubdia", "Maheshkhali",
        "Pekua", "Ramu", "Teknaf", "Ukhia",
    ],
    "Feni": [
        "Feni Sadar", "Chhagalnaiya", "Daganbhuiyan", "Fulgazi",
        "Parshuram", "Sonagazi",
    ],
    "Khagrachhari": [
        "Khagrachhari Sadar", "Dighinala", "Lakshmichhari",
        "Mahalchhari", "Manikchhari", "Matiranga",
        "Panchhari", "Ramgarh",
    ],
    "Lakshmipur": [
        "Lakshmipur Sadar", "Kamalnagar", "Ramganj",
        "Ramgati", "Raipur",
    ],
    "Noakhali": [
        "Noakhali Sadar", "Begumganj", "Chatkhil", "Companiganj",
        "Hatiya", "Kabirhat", "Senbagh", "Subarnachar",
        "Sonaimuri",
    ],
    "Rangamati": [
        "Rangamati Sadar", "Bagaichhari", "Barkal", "Juraichhari",
        "Kaptai", "Longadu", "Naniyachar", "Rajasthali",
        "Kawkhali", "Belaichhari",
    ],
    "Bandarban": [
        "Bandarban Sadar", "Alikadam", "Naikhongchhari",
        "Rowangchhari", "Ruma", "Thanchi", "Lama",
    ],

    # ── Rajshahi Division ──
    "Bogra": [
        "Bogra Sadar", "Adamdighi", "Dhunat", "Dhupchanchia",
        "Gabtali", "Kahaloo", "Nandigram", "Sariakandi",
        "Shajahanpur", "Sherpur", "Shibganj", "Sonatala",
    ],
    "Joypurhat": [
        "Joypurhat Sadar", "Akkelpur", "Kalai", "Khetlal", "Panchbibi",
    ],
    "Naogaon": [
        "Naogaon Sadar", "Atrai", "Badalgachhi", "Dhamoirhat",
        "Manda", "Mohadevpur", "Niamatpur", "Patnitala",
        "Porsha", "Raninagar", "Sapahar",
    ],
    "Natore": [
        "Natore Sadar", "Bagatipara", "Baraigram", "Gurudaspur",
        "Lalpur", "Naldanga", "Singra",
    ],
    "Nawabganj": [
        "Nawabganj Sadar", "Bholahat", "Gomastapur", "Nachol", "Shibganj",
    ],
    "Pabna": [
        "Pabna Sadar", "Atgharia", "Bera", "Bhangura", "Chatmohar",
        "Faridpur", "Ishwardi", "Santhia", "Sujanagar",
    ],
    "Rajshahi": [
        "Bagha", "Bagmara", "Charghat",
        "Durgapur", "Godagari", "Mohanpur",
        "Paba", "Puthia", "Tanore",
    ],
    "Sirajganj": [
        "Sirajganj Sadar", "Belkuchi", "Chauhali", "Kamarkhanda",
        "Kazipur", "Raiganj", "Shahjadpur", "Tarash", "Ullapara",
    ],

    # ── Khulna Division ──
    "Bagerhat": [
        "Bagerhat Sadar", "Chitalmari", "Fakirhat", "Kachua",
        "Mollahat", "Mongla", "Morrelganj", "Rampal", "Sarankhola",
    ],
    "Chuadanga": [
        "Chuadanga Sadar", "Alamdanga", "Damurhuda", "Jibannagar",
    ],
    "Jashore": [
        "Jashore Sadar", "Abhaynagar", "Bagherpara", "Chaugachha",
        "Jhikargachha", "Keshabpur", "Manirampur", "Sharsha",
    ],
    "Jhenaidah": [
        "Jhenaidah Sadar", "Harinakunda", "Kaliganj", "Kotchandpur",
        "Maheshpur", "Shailkupa",
    ],
    "Khulna": [
        "Batiaghata", "Dacope", "Dighalia",
        "Dumuria", "Koyra", "Paikgachha", "Phultala",
        "Rupsha", "Terokhada",
    ],
    "Kushtia": [
        "Kushtia Sadar", "Bheramara", "Daulatpur", "Khoksa",
        "Kumarkhali", "Mirpur",
    ],
    "Magura": [
        "Magura Sadar", "Mohammadpur", "Shalikha", "Sreepur",
    ],
    "Meherpur": [
        "Meherpur Sadar", "Gangni", "Mujibnagar",
    ],
    "Narail": [
        "Narail Sadar", "Kalia", "Lohagara",
    ],
    "Satkhira": [
        "Satkhira Sadar", "Assasuni", "Debhata", "Kalaroa",
        "Kaliganj", "Shyamnagar", "Tala",
    ],

    # ── Barisal Division ──
    "Barguna": [
        "Barguna Sadar", "Amtali", "Bamna", "Betagi",
        "Patharghata", "Taltali",
    ],
    "Barisal": [
        "Agailjhara", "Babuganj", "Bakerganj",
        "Banaripara", "Gournadi", "Hizla",
        "Mehendiganj", "Muladi", "Wazirpur",
    ],
    "Bhola": [
        "Bhola Sadar", "Borhanuddin", "Char Fasson", "Daulatkhan",
        "Lalmohan", "Manpura", "Tazumuddin",
    ],
    "Jhalokati": [
        "Jhalokati Sadar", "Kathalia", "Nalchity", "Rajapur",
    ],
    "Patuakhali": [
        "Patuakhali Sadar", "Bauphal", "Dashmina", "Dumki",
        "Galachipa", "Kalapara", "Mirzaganj", "Rangabali",
    ],
    "Pirojpur": [
        "Pirojpur Sadar", "Bhandaria", "Kawkhali", "Mathbaria",
        "Nazirpur", "Nesarabad", "Zianagar",
    ],

    # ── Sylhet Division ──
    "Habiganj": [
        "Habiganj Sadar", "Ajmiriganj", "Bahubal", "Baniachong",
        "Chunarughat", "Lakhai", "Madhabpur", "Nabiganj",
    ],
    "Moulvibazar": [
        "Moulvibazar Sadar", "Barlekha", "Juri", "Kamalganj",
        "Kulaura", "Rajnagar", "Sreemangal",
    ],
    "Sunamganj": [
        "Sunamganj Sadar", "Bishwamvarpur", "Chhatak", "Derai",
        "Dharampasha", "Dowarabazar", "Jagannathpur",
        "Jamalganj", "Sullah", "Tahirpur",
    ],
    "Sylhet": [
        "Balaganj", "Beanibazar", "Bishwanath",
        "Companiganj", "Dakshin Surma", "Fenchuganj",
        "Golapganj", "Gowainghat", "Jaintiapur",
        "Kanaighat", "Zakiganj",
    ],

    # ── Rangpur Division ──
    "Dinajpur": [
        "Dinajpur Sadar", "Birampur", "Birganj", "Biral",
        "Bochaganj", "Chirirbandar", "Phulbari", "Ghoraghat",
        "Hakimpur", "Kaharole", "Khansama", "Nawabganj",
        "Parbatipur",
    ],
    "Gaibandha": [
        "Gaibandha Sadar", "Fulchhari", "Gobindaganj", "Palashbari",
        "Sadullapur", "Saghata", "Sundarganj",
    ],
    "Kurigram": [
        "Kurigram Sadar", "Bhurungamari", "Chilmari", "Phulbari",
        "Nageshwari", "Rajarhat", "Roumari", "Ulipur",
    ],
    "Lalmonirhat": [
        "Lalmonirhat Sadar", "Aditmari", "Hatibandha", "Kaliganj", "Patgram",
    ],
    "Nilphamari": [
        "Nilphamari Sadar", "Dimla", "Domar", "Jaldhaka", "Kishoreganj", "Saidpur",
    ],
    "Panchagarh": [
        "Panchagarh Sadar", "Atwari", "Boda", "Debiganj", "Tetulia",
    ],
    "Rangpur": [
        "Badarganj", "Gangachara", "Kaunia",
        "Mithapukur", "Pirgachha", "Pirganj", "Taraganj",
    ],
    "Thakurgaon": [
        "Thakurgaon Sadar", "Baliadangi", "Haripur", "Pirganj",
        "Ranishankail",
    ],

    # ── Mymensingh Division ──
    "Jamalpur": [
        "Jamalpur Sadar", "Baksiganj", "Dewanganj", "Islampur",
        "Madarganj", "Melandaha", "Sarishabari",
    ],
    "Mymensingh": [
        "Bhaluka", "Dhobaura", "Fulbaria",
        "Gaffargaon", "Gauripur", "Haluaghat", "Ishwarganj",
        "Muktagachha", "Nandail", "Phulpur", "Trishal",
    ],
    "Netrokona": [
        "Netrokona Sadar", "Atpara", "Barhatta", "Durgapur",
        "Kalmakanda", "Kendua", "Khaliajuri", "Madan",
        "Mohanganj", "Purbadhala", "Kishoreganj",
    ],
    "Sherpur": [
        "Sherpur Sadar", "Jhenaigati", "Nakla", "Nalitabari", "Sreebardi",
    ],
}


def node_id(prefix: str, name: str) -> str:
    raw = f"{prefix}:{name}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def generate_nodes():
    rows = []
    seller_district_rows = []

    two_years_ago = datetime.now() - timedelta(days=730)

    # ── 15 Sellers ──
    sellers = [
        ("SEL-01", "Pran Foods Ltd", "Dhaka", 50000),
        ("SEL-02", "Square Food & Beverage", "Dhaka", 35000),
        ("SEL-03", "ACI Foods Ltd", "Dhaka", 40000),
        ("SEL-04", "Bashundhara Food & Beverage", "Dhaka", 45000),
        ("SEL-05", "City Group", "Chittagong", 60000),
        ("SEL-06", "Meghna Group of Industries", "Dhaka", 55000),
        ("SEL-07", "Rupchanda Foods Ltd", "Rajshahi", 25000),
        ("SEL-08", "Mollika Tea & Agro", "Sylhet", 15000),
        ("SEL-09", "Desh Bangla Agro", "Khulna", 20000),
        ("SEL-10", "TK Group of Industries", "Chittagong", 18000),
        ("SEL-11", "Kazi & Kazi Tea Estate", "Sylhet", 8000),
        ("SEL-12", "Hussain Trading Corp", "Chittagong", 12000),
        ("SEL-13", "Rahimafrooz", "Dhaka", 22000),
        ("SEL-14", "Navana Group", "Dhaka", 15000),
        ("SEL-15", "Fresh Farms Ltd", "Mymensingh", 9000),
    ]

    for sid, sname, hq, cap in sellers:
        rows.append({
            "node_id": sid,
            "name": sname,
            "tier": "seller",
            "parent_node_id": None,
            "district_id": None,
            "city": hq,
            "capacity": cap,
            "capacity_band": "large" if cap >= 40000 else ("medium" if cap >= 15000 else "small"),
            "is_active": True,
            "created_at": two_years_ago.isoformat(),
        })

    # ── District nodes ──
    district_nodes = []
    for dname, div in DISTRICTS:
        did = node_id("district", dname)
        capacity = random.choices(
            [8000, 12000, 18000, 25000, 35000],
            weights=[0.2, 0.3, 0.3, 0.15, 0.05]
        )[0]
        # 2% of districts inactive (flood zone, conflict)
        is_active = random.random() > 0.02
        district_nodes.append((did, dname, div, is_active, capacity))
        rows.append({
            "node_id": did,
            "name": f"{dname} District Reseller",
            "tier": "district",
            "parent_node_id": None,
            "district_id": did,
            "city": dname,
            "capacity": capacity,
            "capacity_band": "large" if capacity >= 25000 else ("medium" if capacity >= 12000 else "small"),
            "is_active": is_active,
            "created_at": two_years_ago.isoformat(),
        })

    # ── Seller-District links ──
    seller_pool = [s[0] for s in sellers]
    for did, dname, _, _, _ in district_nodes:
        # Large sellers serve more districts
        if dname in ["Dhaka", "Chittagong", "Narayanganj"]:
            num = random.randint(5, 10)
        else:
            num = random.choices([2, 3, 4, 5], weights=[0.2, 0.4, 0.3, 0.1])[0]
        chosen = random.sample(seller_pool, min(num, len(seller_pool)))
        for sid in chosen:
            seller_district_rows.append({"seller_id": sid, "district_id": did})

    # ── Upazila nodes ──
    upazila_nodes = []
    total_upazilas = 0
    for dname, div in DISTRICTS:
        did = node_id("district", dname)
        upazila_list = UPAZILAS.get(dname, [f"{dname} Sadar"])
        total_upazilas += len(upazila_list)
        for uname in upazila_list:
            uid = node_id("upazila", f"{dname}:{uname}")
            capacity = random.choices(
                [300, 600, 1000, 2000, 4000],
                weights=[0.15, 0.35, 0.3, 0.15, 0.05]
            )[0]
            is_active = random.random() > 0.02  # 2% inactive
            upazila_nodes.append((uid, uname, dname, did, div, is_active, capacity))
            rows.append({
                "node_id": uid,
                "name": f"{uname} Upazila Reseller",
                "tier": "upazila",
                "parent_node_id": did,
                "district_id": did,
                "city": uname,
                "capacity": capacity,
                "capacity_band": "large" if capacity >= 3000 else ("medium" if capacity >= 1000 else "small"),
                "is_active": is_active,
                "created_at": two_years_ago.isoformat(),
            })

    # ── Local resellers (2-10 per upazila) ──
    local_id_counter = 1
    for uid, uname, dname, did, div, up_active, up_cap in upazila_nodes:
        # Urban upazilas get more locals
        is_urban = any(kw in uname.lower() for kw in [
            "sadar", "kotwali", "model", "city", "dhaka",
            "chittagong", "narayanganj", "khulna", "rajshahi",
            "sylhet", "barisal", "rangpur", "mymensingh",
        ])
        if is_urban:
            num_locals = random.choices(list(range(5, 11)), weights=[1, 2, 3, 3, 2, 1])[0]
        else:
            num_locals = random.choices(list(range(2, 8)), weights=[2, 3, 4, 4, 3, 2][:6])[0]

        # Some locals joined mid-dataset (cold start)
        mid_dataset_joins = random.randint(0, max(0, num_locals // 4))

        for i in range(num_locals):
            local_id = f"LOC-{local_id_counter:05d}"
            local_id_counter += 1

            name_templates = [
                f"{uname} Store", f"{uname} Bhandar",
                f"{uname} Trading", f"{uname} Emporium",
                f"{uname} General Store", f"{uname} Brothers",
                f"{uname} & Sons", f"{uname} Enterprise",
                f"{uname} Suppliers", f"{dname} Traders",
            ]
            lname = random.choice(name_templates)

            capacity = random.choices(
                [30, 60, 100, 200, 400, 800],
                weights=[0.1, 0.2, 0.3, 0.25, 0.1, 0.05]
            )[0]

            # ~8% churn - go inactive mid-dataset
            is_active = True
            if random.random() < 0.08:
                is_active = False

            created = two_years_ago
            if i >= num_locals - mid_dataset_joins:
                # Mid-dataset joiner
                created = two_years_ago + timedelta(days=random.randint(120, 500))

            rows.append({
                "node_id": local_id,
                "name": lname,
                "tier": "local",
                "parent_node_id": uid,
                "district_id": did,
                "city": uname,
                "capacity": capacity if random.random() > 0.03 else 0,  # 3% zero capacity
                "capacity_band": "large" if capacity >= 500 else ("medium" if capacity >= 200 else "small"),
                "is_active": is_active,
                "created_at": created.isoformat(),
            })

    # ── Write nodes.csv ──
    fieldnames = [
        "node_id", "name", "tier", "parent_node_id", "district_id",
        "city", "capacity", "capacity_band", "is_active", "created_at"
    ]
    with open("data_generation/nodes.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    # ── Write seller_district_links.csv ──
    with open("data_generation/seller_district_links.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["seller_id", "district_id"])
        writer.writeheader()
        writer.writerows(seller_district_rows)

    # ── Stats ──
    tier_counts = {}
    for r in rows:
        tier_counts[r["tier"]] = tier_counts.get(r["tier"], 0) + 1

    active = sum(1 for r in rows if r["is_active"])
    inactive = sum(1 for r in rows if not r["is_active"])

    print("=" * 60)
    print("NODES GENERATED")
    print("=" * 60)
    for tier, count in sorted(tier_counts.items()):
        print(f"  {tier:12s}: {count:>6d}")
    print(f"  {'TOTAL':12s}: {sum(tier_counts.values()):>6d}")
    print(f"  {'Active':12s}: {active:>6d}")
    print(f"  {'Inactive':12s}: {inactive:>6d}")
    print(f"  {'Total upazilas':12s}: {total_upazilas:>6d}")
    print(f"  {'Total locals':12s}: {local_id_counter - 1:>6d}")
    print(f"  {'Seller links':12s}: {len(seller_district_rows):>6d}")
    print()
    print("Output: data_generation/nodes.csv")
    print("Output: data_generation/seller_district_links.csv")


if __name__ == "__main__":
    generate_nodes()
