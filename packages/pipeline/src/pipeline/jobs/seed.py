"""Seed 2 years of Bangladesh-wide demand data: 64 districts, 495 upazilas, 20 products."""

import argparse
import asyncio
import pickle
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import (
    Customer,
    InventoryState,
    Node,
    Product,
    Transaction,
)
from core.models.layer2_forecasting import (
    DemandForecast,
    LgbModel,
    PipelineCheckpoint,
    RecsysScore,
)
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as upsert

logger = structlog.get_logger()

rng = np.random.default_rng(42)
_SEED_START: date = date(2024, 6, 1)
_SEED_END: date = date(2026, 6, 9)
_SEED_DAYS: int = 0  # computed in seed_all()

# ─── 64 Districts ─────────────────────────────────────────────
DISTRICTS: dict[str, dict[str, Any]] = {
    "Bagerhat": {"div": "Khulna", "pf": 0.6, "urban": 0.15},
    "Bandarban": {"div": "Chittagong", "pf": 0.3, "urban": 0.10},
    "Barguna": {"div": "Barisal", "pf": 0.4, "urban": 0.12},
    "Barishal": {"div": "Barisal", "pf": 1.0, "urban": 0.35},
    "Bhola": {"div": "Barisal", "pf": 0.7, "urban": 0.14},
    "Bogura": {"div": "Rajshahi", "pf": 1.4, "urban": 0.30},
    "Brahmanbaria": {"div": "Chittagong", "pf": 1.2, "urban": 0.20},
    "Chandpur": {"div": "Chittagong", "pf": 1.0, "urban": 0.18},
    "Chapai Nawabganj": {"div": "Rajshahi", "pf": 0.7, "urban": 0.16},
    "Chattogram": {"div": "Chittagong", "pf": 3.5, "urban": 0.60},
    "Chuadanga": {"div": "Khulna", "pf": 0.5, "urban": 0.18},
    "Cox's Bazar": {"div": "Chittagong", "pf": 1.1, "urban": 0.22},
    "Cumilla": {"div": "Chittagong", "pf": 2.4, "urban": 0.28},
    "Dhaka": {"div": "Dhaka", "pf": 5.6, "urban": 0.85},
    "Dinajpur": {"div": "Rangpur", "pf": 1.3, "urban": 0.22},
    "Faridpur": {"div": "Dhaka", "pf": 0.8, "urban": 0.18},
    "Feni": {"div": "Chittagong", "pf": 0.7, "urban": 0.20},
    "Gaibandha": {"div": "Rangpur", "pf": 1.0, "urban": 0.14},
    "Gazipur": {"div": "Dhaka", "pf": 2.0, "urban": 0.40},
    "Gopalganj": {"div": "Dhaka", "pf": 0.5, "urban": 0.15},
    "Habiganj": {"div": "Sylhet", "pf": 0.9, "urban": 0.18},
    "Jamalpur": {"div": "Mymensingh", "pf": 1.0, "urban": 0.16},
    "Jashore": {"div": "Khulna", "pf": 1.2, "urban": 0.25},
    "Jhalokati": {"div": "Barisal", "pf": 0.3, "urban": 0.14},
    "Jhenaidah": {"div": "Khulna", "pf": 0.7, "urban": 0.16},
    "Joypurhat": {"div": "Rajshahi", "pf": 0.4, "urban": 0.15},
    "Khagrachhari": {"div": "Chittagong", "pf": 0.3, "urban": 0.12},
    "Khulna": {"div": "Khulna", "pf": 1.0, "urban": 0.45},
    "Kishoreganj": {"div": "Dhaka", "pf": 1.3, "urban": 0.16},
    "Kurigram": {"div": "Rangpur", "pf": 0.9, "urban": 0.12},
    "Kushtia": {"div": "Khulna", "pf": 0.8, "urban": 0.22},
    "Lakshmipur": {"div": "Chittagong", "pf": 0.7, "urban": 0.16},
    "Lalmonirhat": {"div": "Rangpur", "pf": 0.6, "urban": 0.14},
    "Madaripur": {"div": "Dhaka", "pf": 0.5, "urban": 0.14},
    "Magura": {"div": "Khulna", "pf": 0.4, "urban": 0.15},
    "Manikganj": {"div": "Dhaka", "pf": 0.6, "urban": 0.16},
    "Meherpur": {"div": "Khulna", "pf": 0.3, "urban": 0.16},
    "Moulvibazar": {"div": "Sylhet", "pf": 0.8, "urban": 0.18},
    "Munshiganj": {"div": "Dhaka", "pf": 0.7, "urban": 0.22},
    "Mymensingh": {"div": "Mymensingh", "pf": 2.2, "urban": 0.30},
    "Naogaon": {"div": "Rajshahi", "pf": 1.1, "urban": 0.14},
    "Narail": {"div": "Khulna", "pf": 0.3, "urban": 0.15},
    "Narayanganj": {"div": "Dhaka", "pf": 1.5, "urban": 0.55},
    "Narsingdi": {"div": "Dhaka", "pf": 1.0, "urban": 0.25},
    "Natore": {"div": "Rajshahi", "pf": 0.7, "urban": 0.20},
    "Netrokona": {"div": "Mymensingh", "pf": 0.9, "urban": 0.14},
    "Nilphamari": {"div": "Rangpur", "pf": 0.7, "urban": 0.16},
    "Noakhali": {"div": "Chittagong", "pf": 1.4, "urban": 0.18},
    "Pabna": {"div": "Rajshahi", "pf": 1.1, "urban": 0.22},
    "Panchagarh": {"div": "Rangpur", "pf": 0.5, "urban": 0.14},
    "Patuakhali": {"div": "Barisal", "pf": 0.7, "urban": 0.14},
    "Pirojpur": {"div": "Barisal", "pf": 0.5, "urban": 0.15},
    "Rajbari": {"div": "Dhaka", "pf": 0.5, "urban": 0.16},
    "Rajshahi": {"div": "Rajshahi", "pf": 1.1, "urban": 0.40},
    "Rangamati": {"div": "Chittagong", "pf": 0.3, "urban": 0.14},
    "Rangpur": {"div": "Rangpur", "pf": 1.2, "urban": 0.30},
    "Satkhira": {"div": "Khulna", "pf": 0.9, "urban": 0.16},
    "Shariatpur": {"div": "Dhaka", "pf": 0.5, "urban": 0.14},
    "Sherpur": {"div": "Mymensingh", "pf": 0.6, "urban": 0.14},
    "Sirajganj": {"div": "Rajshahi", "pf": 1.3, "urban": 0.18},
    "Sunamganj": {"div": "Sylhet", "pf": 1.1, "urban": 0.14},
    "Sylhet": {"div": "Sylhet", "pf": 1.5, "urban": 0.40},
    "Tangail": {"div": "Dhaka", "pf": 1.6, "urban": 0.20},
    "Thakurgaon": {"div": "Rangpur", "pf": 0.6, "urban": 0.15},
}

# ─── 495 Upazilas ─────────────────────────────────────────────
UPAZILAS: dict[str, list[str]] = {
    "Cumilla": ["Debidwar", "Barura", "Brahmanpara", "Chandina", "Chauddagram", "Daudkandi",
                "Homna", "Laksam", "Muradnagar", "Nangalkot", "Cumilla_Sadar", "Meghna",
                "Monohargonj", "Sadar_Dakshin", "Titas", "Burichang", "Lalmai"],
    "Feni": ["Chhagalnaiya", "Feni_Sadar", "Sonagazi", "Fulgazi", "Parshuram", "Daganbhuiyan"],
    "Brahmanbaria": ["Brahmanbaria_Sadar", "Kasba", "Nasirnagar", "Sarail", "Ashuganj",
                     "Akhaura", "Nabinagar", "Bancharampur", "Bijoynagar"],
    "Rangamati": ["Rangamati_Sadar", "Kaptai", "Kawkhali_Rangamati", "Baghaichhari", "Barkal",
                  "Langadu", "Rajasthali", "Bilaichhari", "Juraichhari", "Naniarchar"],
    "Noakhali": ["Noakhali_Sadar", "Companyganj", "Begumganj", "Hatia", "Subarnachar",
                 "Kabirhat", "Senbagh", "Chatkhil", "Sonaimuri"],
    "Chandpur": ["Haimchar", "Kachua_Chandpur", "Shahrasti", "Chandpur_Sadar", "Motlab_Dakshin",
                 "Hajiganj", "Motlab_Uttar", "Faridganj"],
    "Lakshmipur": ["Lakshmipur_Sadar", "Kamalnagar", "Raypur", "Ramgati", "Ramganj"],
    "Chattogram": ["Rangunia", "Sitakunda", "Mirsharai", "Patiya", "Sandwip", "Banshkhali",
                   "Boalkhali", "Anwara", "Chandanaish", "Satkania", "Lohagara_Chattogram",
                   "Hathazari", "Fatikchhari", "Rauzan", "Karnaphuli"],
    "Cox's Bazar": ["Coxs_Bazar_Sadar", "Chakaria", "Kutubdia", "Ukhia", "Maheshkhali",
                    "Pekua", "Ramu", "Teknaf"],
    "Khagrachhari": ["Khagrachhari_Sadar", "Dighinala", "Panchhari", "Lakshmichhari",
                     "Mahalchhari", "Manikchhari", "Ramgarh", "Matiranga", "Guimara"],
    "Bandarban": ["Bandarban_Sadar", "Alikadam", "Naikhongchhari", "Rowangchhari",
                  "Lama", "Ruma", "Thanchi"],
    "Sirajganj": ["Belkuchi", "Chauhali", "Kamarkhanda", "Kazipur", "Raiganj",
                  "Shahjadpur", "Sirajganj_Sadar", "Tarash", "Ullahpara"],
    "Pabna": ["Sujanagar", "Ishwardi", "Bhangura", "Pabna_Sadar", "Bera", "Atgharia",
              "Chatmohar", "Santhia", "Faridpur_Pabna"],
    "Bogura": ["Kahalu", "Bogura_Sadar", "Sariakandi", "Shajahanpur", "Dupchanchia",
               "Adamdighi", "Nandigram", "Sonatala", "Dhunat", "Gabtali",
               "Sherpur_Bogura", "Shibganj_Bogura"],
    "Rajshahi": ["Paba", "Durgapur_Rajshahi", "Mohanpur_Rajshahi", "Charghat",
                 "Puthia", "Bagha", "Godagari", "Tanore", "Bagmara"],
    "Natore": ["Natore_Sadar", "Singra", "Baraigram", "Bagatipara", "Lalpur",
               "Gurudaspur", "Naldanga"],
    "Joypurhat": ["Akkelpur", "Joypurhat_Sadar", "Kalai", "Khetlal", "Panchbibi"],
    "Chapai Nawabganj": ["Chapai_Nawabganj_Sadar", "Gomastapur", "Nachol", "Bholahat",
                         "Shibganj_CN"],
    "Naogaon": ["Naogaon_Sadar", "Manda", "Niamatpur", "Atrai", "Raninagar",
                "Patnitala", "Dhamoirhat", "Sapahar", "Porsha", "Badalgachhi",
                "Mohadevpur"],
    "Jashore": ["Jashore_Sadar", "Abhaynagar", "Keshabpur", "Bagherpara", "Jhikargachha",
                "Chaugachha", "Manirampur", "Sharsha"],
    "Khulna": ["Khulna_Sadar", "Dighalia", "Phultala", "Terokhada", "Rupsha",
               "Dumuria", "Paikgachha", "Koyra", "Dakop"],
    "Kushtia": ["Kushtia_Sadar", "Kumarkhali", "Khoksa", "Mirpur_Kushtia",
                "Daulatpur_Kushtia", "Bheramara"],
    "Satkhira": ["Satkhira_Sadar", "Assasuni", "Debhata", "Kalaroa", "Kaliganj_Satkhira",
                 "Shyamnagar", "Tala"],
    "Jhenaidah": ["Jhenaidah_Sadar", "Shailkupa", "Harinakunda", "Kaliganj_Jhenaidah",
                  "Kotchandpur", "Maheshpur_Jhenaidah"],
    "Bagerhat": ["Bagerhat_Sadar", "Mollahat", "Sarankhola", "Rampal", "Morelganj",
                 "Kachua_Bagerhat", "Mongla", "Chitalmari", "Fakirhat"],
    "Chuadanga": ["Chuadanga_Sadar", "Alamdanga", "Damurhuda", "Jibannagar"],
    "Magura": ["Magura_Sadar", "Mohammadpur_Magura", "Shalikha", "Sreepur_Magura"],
    "Narail": ["Narail_Sadar", "Lohagara_Narail", "Kalia"],
    "Meherpur": ["Meherpur_Sadar", "Mujibnagar", "Gangni"],
    "Barishal": ["Barishal_Sadar", "Bakerganj", "Babuganj", "Wazirpur", "Banaripara",
                 "Gournadi", "Agailjhara", "Mehendiganj", "Muladi", "Hizla"],
    "Patuakhali": ["Patuakhali_Sadar", "Bauphal", "Dashmina", "Galachipa", "Kalapara",
                   "Mirzaganj", "Dumki", "Rangabali"],
    "Bhola": ["Bhola_Sadar", "Borhanuddin", "Charfesson", "Doulatkhan", "Lalmohan",
              "Manpura", "Tazumuddin"],
    "Pirojpur": ["Pirojpur_Sadar", "Nazirpur", "Kawkhali_Pirojpur", "Bhandaria",
                 "Mathbaria", "Nesarabad", "Zianagar"],
    "Barguna": ["Barguna_Sadar", "Amtali", "Betagi", "Bamna", "Patharghata", "Taltali"],
    "Jhalokati": ["Jhalokati_Sadar", "Kathalia", "Nalchity", "Rajapur"],
    "Sylhet": ["Sylhet_Sadar", "Beanibazar", "Bishwanath", "Dakshin_Surma",
               "Balaganj", "Companiganj_Sylhet", "Fenchuganj", "Golapganj",
               "Gowainghat", "Jaintiapur", "Kanaighat", "Zakiganj", "Osmaninagar"],
    "Sunamganj": ["Sunamganj_Sadar", "Bishwamvarpur", "Chhatak", "Derai", "Dharampasha",
                  "Dowarabazar", "Jagannathpur", "Jamalganj", "Sullah", "Tahirpur",
                  "Shantiganj", "Madhyanagar"],
    "Habiganj": ["Habiganj_Sadar", "Ajmiriganj", "Bahubal", "Banaiyach", "Chunarughat",
                 "Lakhai", "Madhabpur", "Nabiganj", "Shayestaganj"],
    "Moulvibazar": ["Moulvibazar_Sadar", "Barlekha", "Juri", "Kamalganj",
                    "Kulaura", "Rajnagar", "Sreemangal"],
    "Rangpur": ["Rangpur_Sadar", "Badarganj", "Gangachara", "Kaunia", "Mithapukur",
                "Pirgachha", "Pirganj_Rangpur", "Taraganj"],
    "Nilphamari": ["Nilphamari_Sadar", "Dimla", "Domar", "Jaldhaka", "Kishoreganj_Nilphamari",
                   "Saidpur"],
    "Dinajpur": ["Dinajpur_Sadar", "Birampur", "Birganj_Dinajpur", "Birol", "Bochaganj",
                 "Chirirbandar", "Phulbari_Dinajpur", "Ghoraghat", "Hakimpur",
                 "Kaharole", "Khansama", "Nawabganj_Dinajpur", "Parbatipur"],
    "Thakurgaon": ["Thakurgaon_Sadar", "Baliadangi", "Haripur_Thakurgaon",
                   "Pirganj_Thakurgaon", "Ranisankail"],
    "Gaibandha": ["Gaibandha_Sadar", "Fulchhari", "Gobindaganj", "Palashbari",
                  "Sadullapur", "Sundarganj", "Saghata"],
    "Kurigram": ["Kurigram_Sadar", "Bhurungamari", "Chilmari", "Phulbari_Kurigram",
                 "Nageshwari", "Rajarhat", "Raumari", "Ulipur", "Rowmari"],
    "Lalmonirhat": ["Lalmonirhat_Sadar", "Aditmari", "Hatibandha", "Kaliganj_Lalmonirhat",
                    "Patgram"],
    "Panchagarh": ["Panchagarh_Sadar", "Atwari", "Boda", "Debiganj", "Tetulia"],
    "Mymensingh": ["Mymensingh_Sadar", "Bhaluka", "Trishal", "Haluaghat", "Muktagachha",
                   "Dhobaura", "Fulbaria", "Gaffargaon", "Gauripur", "Ishwarganj",
                   "Nandail", "Phulpur", "Tara_Khanda"],
    "Jamalpur": ["Jamalpur_Sadar", "Dewanganj", "Baksiganj", "Islampur_Jamalpur",
                 "Madarganj", "Melandaha", "Sarishabari"],
    "Netrokona": ["Netrokona_Sadar", "Atpara", "Barhatta", "Durgapur_Netrokona",
                  "Khaliajuri", "Kalmakanda", "Kendua", "Madan", "Mohanganj",
                  "Purbadhala"],
    "Sherpur": ["Sherpur_Sadar", "Jhenaigati", "Nalitabari", "Nakla", "Sreebardi"],
    "Dhaka": ["Savar", "Dhamrai", "Keraniganj", "Nawabganj_Dhaka", "Dohar"],
    "Faridpur": ["Faridpur_Sadar", "Alfadanga", "Boalmari", "Sadarpur", "Nagarkanda",
                 "Bhanga", "Char_Bhadrasan", "Madhukhali", "Saltha"],
    "Tangail": ["Tangail_Sadar", "Basail", "Bhuapur", "Delduar", "Ghatail", "Gopalpur_Tangail",
                "Madhupur", "Mirzapur", "Nagarpur", "Sakhipur", "Kalihati", "Dhanbari"],
    "Gazipur": ["Gazipur_Sadar", "Kaliakair", "Kapasia", "Sreepur_Gazipur", "Kaliganj_Gazipur"],
    "Narayanganj": ["Araihazar", "Bandar", "Narayanganj_Sadar", "Rupganj", "Sonargaon"],
    "Kishoreganj": ["Itna", "Katiadi", "Bhairab", "Tarail", "Hossainpur", "Pakundia",
                    "Kuliarchar", "Kishoreganj_Sadar", "Karimganj", "Bajitpur",
                    "Austagram", "Mithamain", "Nikli"],
    "Narsingdi": ["Belabo", "Monohardi", "Narsingdi_Sadar", "Palash", "Raipura", "Shibpur"],
    "Munshiganj": ["Munshiganj_Sadar", "Srinagar", "Sirajdikhan", "Lohajang",
                   "Gajaria", "Tongibari"],
    "Manikganj": ["Manikganj_Sadar", "Saturia", "Shibaloy", "Ghior", "Harirampur",
                  "Singair", "Daulatpur_Manikganj"],
    "Gopalganj": ["Gopalganj_Sadar", "Kashiani", "Tungipara", "Kotalipara", "Maksudpur"],
    "Shariatpur": ["Shariatpur_Sadar", "Naria", "Jajira", "Gosairhat", "Bhedarganj",
                   "Damudya"],
    "Madaripur": ["Madaripur_Sadar", "Shibchar", "Kalkini", "Rajoir", "Dasar"],
    "Rajbari": ["Rajbari_Sadar", "Goalanda", "Pangsha", "Baliakandi", "Kalukhali"],
}

# ─── Products ─────────────────────────────────────────────────
PRODUCTS_DATA: list[dict[str, Any]] = [
    dict(product_id="RICE_COARSE", name="Coarse Rice", category="staple",
         base_price=46.0, holding_cost=0.5, base_demand=100, cv_error=0.12),
    dict(product_id="RICE_MEDIUM", name="Medium Rice", category="staple",
         base_price=55.0, holding_cost=0.6, base_demand=80, cv_error=0.10),
    dict(product_id="RICE_FINE", name="Fine Rice", category="staple",
         base_price=70.0, holding_cost=0.7, base_demand=40, cv_error=0.15),
    dict(product_id="ATTA", name="Wheat Flour", category="staple",
         base_price=38.0, holding_cost=0.4, base_demand=60, cv_error=0.11),
    dict(product_id="LENTIL_MASOOR", name="Masoor Dal", category="pulse",
         base_price=120.0, holding_cost=0.8, base_demand=50, cv_error=0.13),
    dict(product_id="LENTIL_MUG", name="Mug Dal", category="pulse",
         base_price=130.0, holding_cost=0.8, base_demand=30, cv_error=0.14),
    dict(product_id="OIL_SOYBEAN", name="Soybean Oil", category="oil",
         base_price=180.0, holding_cost=1.2, base_demand=70, cv_error=0.09),
    dict(product_id="OIL_PALM", name="Palm Oil", category="oil",
         base_price=155.0, holding_cost=1.0, base_demand=50, cv_error=0.10),
    dict(product_id="SUGAR", name="Sugar", category="dry_goods",
         base_price=130.0, holding_cost=0.6, base_demand=40, cv_error=0.08),
    dict(product_id="SALT", name="Salt", category="dry_goods",
         base_price=35.0, holding_cost=0.3, base_demand=60, cv_error=0.07),
    dict(product_id="ONION", name="Onion", category="spice",
         base_price=50.0, holding_cost=1.5, base_demand=90, cv_error=0.18),
    dict(product_id="GARLIC", name="Garlic", category="spice",
         base_price=120.0, holding_cost=1.0, base_demand=30, cv_error=0.16),
    dict(product_id="GINGER", name="Ginger", category="spice",
         base_price=110.0, holding_cost=1.2, base_demand=20, cv_error=0.17),
    dict(product_id="CUMIN", name="Cumin", category="spice",
         base_price=575.0, holding_cost=1.0, base_demand=10, cv_error=0.20),
    dict(product_id="TURMERIC", name="Turmeric", category="spice",
         base_price=250.0, holding_cost=1.0, base_demand=12),
    dict(product_id="CHILLI", name="Dried Chilli", category="spice",
         base_price=140.0, holding_cost=1.2, base_demand=15),
    dict(product_id="APPLE", name="Apple", category="fruit",
         base_price=230.0, holding_cost=3.0, base_demand=15, cv_error=0.22),
    dict(product_id="BANANA", name="Banana", category="fruit",
         base_price=30.0, holding_cost=2.0, base_demand=80, cv_error=0.19),
    dict(product_id="CHIRA", name="Chira", category="dry_food",
         base_price=60.0, holding_cost=0.5, base_demand=25, cv_error=0.10),
    dict(product_id="MURI", name="Muri", category="dry_food",
         base_price=55.0, holding_cost=0.4, base_demand=20, cv_error=0.10),
]
PRODUCT_IDS = [p["product_id"] for p in PRODUCTS_DATA]

# ─── L1 cache: all node_ids + district mapping ────────────────
ALL_NODE_IDS: list[str] = []
NODE_TO_DISTRICT: dict[str, str] = {}
NODE_RECORDS: list[dict[str, Any]] = []
CUSTOMER_IDS: dict[str, list[str]] = {}


class _DummyLgb:
    """Picklable dummy model for seed data."""
    feature_names_ = ["f_ts_lag_1", "f_ts_lag_2", "f_prd_log_price"]
    def predict(self, X):
        return np.full(len(X), 50.0)


def _build_nodes() -> list[dict[str, Any]]:
    for district, upazilas in UPAZILAS.items():
        d = DISTRICTS[district]
        for i, up in enumerate(upazilas):
            uid = up.lower().replace(" ", "_").replace("-", "_").replace("'", "")
            uid = uid.replace("(", "").replace(")", "")
            urban = d["urban"] > 0.3
            node_type = (
                "urban_wholesale" if i == 0 and urban
                else "urban_retail" if urban
                else "rural_retail"
            )
            cap = round(d["pf"] * (100 + int(rng.integers(-20, 20))) / len(upazilas), 1)
            NODE_RECORDS.append({
                "node_id": uid,
                "name": up.replace("_", " "),
                "tier": "retail",
                "node_type": node_type,
                "upazila_id": uid,
                "district_id": district,
                "city": district,
                "district": district,
                "capacity": max(cap, 5.0),
            })
            ALL_NODE_IDS.append(uid)
            NODE_TO_DISTRICT[uid] = district
            n_cust = rng.integers(20, 80)
            CUSTOMER_IDS[uid] = [
                f"CUST_{uid}_{j}"
                for j in range(int(n_cust))
            ]
    return NODE_RECORDS


# ─── Event calendar ───────────────────────────────────────────
_RAMADAN: list[tuple[date, date]] = [
    (date(2025, 3, 1), date(2025, 3, 30)),
    (date(2026, 2, 18), date(2026, 3, 19)),
]
_EID_FITR = [date(2025, 3, 31), date(2026, 3, 20)]
_EID_ADHA = [date(2025, 6, 6), date(2026, 5, 27)]


def _se(d: date, prod: str, district: str) -> float:
    """Seasonal + event multiplier for one (date, product, district)."""
    m = 1.0
    # Harvests — boost rice supply
    for pid, s_y, s_m, s_d, e_y, e_m, e_d, mult in (
        ("RICE_COARSE", 2025, 4, 15, 2025, 5, 31, 1.3),
        ("RICE_COARSE", 2026, 4, 15, 2026, 5, 31, 1.3),
        ("RICE_COARSE", 2025, 7, 15, 2025, 8, 31, 1.15),
        ("RICE_COARSE", 2024, 10, 15, 2024, 11, 30, 1.2),
        ("RICE_COARSE", 2025, 10, 15, 2025, 11, 30, 1.2),
    ):
        s = date(s_y, s_m, s_d)
        e = date(e_y, e_m, e_d)
        if prod == pid and s <= d <= e:
            m *= mult
    for pid in ("RICE_MEDIUM", "RICE_FINE"):
        for s_y, s_m, s_d, e_y, e_m, e_d in (
            (2025, 4, 15, 2025, 5, 31), (2026, 4, 15, 2026, 5, 31),
        ):
            if date(s_y, s_m, s_d) <= d <= date(e_y, e_m, e_d):
                m *= 1.1

    # Floods — supply disruption
    flood_districts = {"Feni", "Noakhali", "Cumilla", "Lakshmipur", "Brahmanbaria",
                       "Habiganj", "Moulvibazar", "Cox's Bazar"}
    if date(2024, 8, 14) <= d <= date(2024, 9, 5) and district in flood_districts:
        m *= 0.2
    if date(2024, 10, 1) <= d <= date(2024, 10, 7) and district in {"Sherpur", "Mymensingh"}:
        m *= 0.3

    # Political unrest — all markets closed
    if date(2024, 7, 16) <= d <= date(2024, 7, 23):
        m *= 0.0

    # Iran war panic — oil/sugar spike
    if date(2026, 3, 1) <= d <= date(2026, 3, 15):
        if prod in ("OIL_SOYBEAN", "OIL_PALM", "SUGAR", "CUMIN"):
            m *= 1.5

    # Ramadan
    for rs, re in _RAMADAN:
        if rs <= d <= re:
            days_left = (re - d).days
            m *= 1.5 if days_left <= 10 else 1.2

    # Eid ul-Fitr — 3 days before spike, day-of crash
    for eid in _EID_FITR:
        diff = (eid - d).days
        if 0 <= diff <= 3:
            m *= 2.0
        elif -2 <= diff < 0:
            m *= 0.3

    # Eid ul-Adha — spice boost
    for eid_ad in _EID_ADHA:
        days_to = (eid_ad - d).days
        spice_set = {"CUMIN", "TURMERIC", "GARLIC", "GINGER", "ONION"}
        if 0 <= days_to <= 3 and prod in spice_set:
            m *= 1.8
        elif 0 <= days_to <= 3:
            m *= 1.3

    # Pahela Baishakh
    if d.month == 4 and d.day == 14:
        m *= 1.15

    return m


# ─── Node-product daily qty generator (vectorised for 1 node × 1 product) ──
def _gen_ts(node_id: str, district: str, prod: dict[str, Any]) -> pd.DataFrame:
    dates = pd.date_range(_SEED_START, periods=_SEED_DAYS, freq="D")
    n = len(dates)
    is_urban = DISTRICTS.get(district, {}).get("urban", 0.2) > 0.3
    urban_mul = 1.3 if is_urban else 0.8
    base = prod["base_demand"] * DISTRICTS[district]["pf"] * urban_mul
    mult = np.array([_se(d.date(), prod["product_id"], district) for d in dates], dtype=np.float64)
    noise = rng.lognormal(0.0, 0.15, n)
    stockout_p = 0.01 + 0.15 * (mult < 0.5).astype(float)
    stockout = rng.uniform(size=n) < stockout_p
    qty = base * mult * noise
    qty = np.where(stockout, 0.0, qty).clip(0, base * 5)
    unit_price = prod["base_price"] * (1.0 + 0.3 * (1.0 - mult.clip(0.3, 1.0)))
    censoring_point = (base * 5 * 0.9) if prod["base_demand"] > 50 else None
    is_censored = qty > base * 5 * 0.95
    cids = CUSTOMER_IDS.get(node_id, [])
    return pd.DataFrame({
        "txn_id": [f"TXN_{node_id}_{prod['product_id']}_{d.strftime('%Y%m%d')}" for d in dates],
        "from_node_id": node_id,
        "to_node_id": None,
        "customer_id": [rng.choice(cids) if cids else None for _ in dates],
        "order_type": "sale",
        "product_id": prod["product_id"],
        "quantity": qty.round(1),
        "unit_price": unit_price.round(1),
        "txn_date": dates,
        "is_censored": is_censored.tolist(),
        "censoring_point": [censoring_point] * n,
    })


# ─── DB operations ────────────────────────────────────────────
DB_PRODUCT_KEYS = {"product_id", "name", "category", "base_price", "holding_cost", "cv_error"}


async def _seed_nodes(session) -> None:
    for n in NODE_RECORDS:
        stmt = upsert(Node).values(**n).on_conflict_do_update(
            index_elements=["node_id"], set_=n)
        await session.execute(stmt)


async def _seed_products(session) -> None:
    for p in PRODUCTS_DATA:
        vals = {k: v for k, v in p.items() if k in DB_PRODUCT_KEYS}
        stmt = upsert(Product).values(**vals).on_conflict_do_update(
            index_elements=["product_id"], set_=vals)
        await session.execute(stmt)


async def _seed_customers(session) -> None:
    rows: list[dict] = []
    for uid, cids in CUSTOMER_IDS.items():
        dname = NODE_TO_DISTRICT[uid]
        for cid in cids:
            rows.append({
                "customer_id": cid,
                "upazila_id": uid,
                "district_id": dname,
                "signup_date": _SEED_START - timedelta(days=int(rng.integers(30, 365))),
                "status": "active",
                "address_raw": f"Customer {cid} in {dname}",
            })
    await session.execute(Customer.__table__.insert(), rows)
    logger.info("seed.customers", count=len(rows))


async def _seed_transactions(session, batch: int) -> int:
    total = 0
    for node_id in ALL_NODE_IDS:
        district = NODE_TO_DISTRICT[node_id]
        all_rows: list[dict] = []
        for prod in PRODUCTS_DATA:
            df = _gen_ts(node_id, district, prod)
            all_rows.extend(df.to_dict("records"))
            total += len(df)
        for i in range(0, len(all_rows), batch):
            await session.execute(Transaction.__table__.insert(), all_rows[i:i + batch])
        if ALL_NODE_IDS.index(node_id) % 30 == 0:
            logger.info("seed.txns.progress", node=node_id, total=total)
    return total


async def _seed_inventory(session) -> None:
    rows: list[dict] = []
    for uid in ALL_NODE_IDS:
        dname = NODE_TO_DISTRICT[uid]
        pf = DISTRICTS[dname]["pf"]
        is_urban = DISTRICTS[dname]["urban"] > 0.3
        urban_mul = 1.3 if is_urban else 0.8
        for p in PRODUCTS_DATA:
            daily = p["base_demand"] * pf * urban_mul
            days_cover = 10.0 ** float(rng.uniform(-0.5, 0.5))
            stock = round(daily * days_cover, 1)
            rows.append({
                "node_id": uid,
                "product_id": p["product_id"],
                "current_stock": stock,
                "sales_rate": round(daily * float(rng.uniform(0.7, 1.3)), 2),
                "last_updated": datetime(2026, 6, 9),
            })
    await session.execute(InventoryState.__table__.insert(), rows)
    logger.info("seed.inventory", count=len(rows))


async def _seed_recsys(session) -> None:
    rows: list[dict] = []
    for uid in ALL_NODE_IDS:
        dname = NODE_TO_DISTRICT[uid]
        pf = DISTRICTS[dname]["pf"]
        for p in PRODUCTS_DATA:
            raw_score = p["base_demand"] * pf / 150.0 + float(rng.uniform(-0.1, 0.1))
            score = round(max(0.0, min(1.0, raw_score)), 4)
            rows.append({
                "node_id": uid,
                "product_id": p["product_id"],
                "score_date": _SEED_END,
                "affinity_score": score,
            })
    await session.execute(RecsysScore.__table__.insert(), rows)
    logger.info("seed.recsys", count=len(rows))


async def _seed_demand_forecasts(session) -> None:
    rows: list[dict] = []
    base_period = _SEED_END
    horizons = [1, 7, 30]
    for uid in ALL_NODE_IDS:
        dname = NODE_TO_DISTRICT[uid]
        pf = DISTRICTS[dname]["pf"]
        is_urban = DISTRICTS[dname]["urban"] > 0.3
        urban_mul = 1.3 if is_urban else 0.8
        for p in PRODUCTS_DATA:
            base = p["base_demand"] * pf * urban_mul
            for horizon in horizons:
                f50 = round(base * float(rng.uniform(0.85, 1.15)), 1)
                f75 = round(f50 * float(rng.uniform(1.05, 1.20)), 1)
                f90 = round(f75 * float(rng.uniform(1.08, 1.25)), 1)
                # SHAP decomposition — realistic proportions of F_P50
                baseline_share = rng.uniform(0.65, 0.78)
                rem = 1.0 - baseline_share
                ts_share = rng.uniform(0.25, 0.35) * rem
                upa_share = rng.uniform(0.10, 0.20) * rem
                hol_share = rng.uniform(0.05, 0.15) * rem
                evt_share = rng.uniform(0.0, 0.10) * rem
                aff_share = rng.uniform(0.05, 0.10) * rem
                cal_share = rng.uniform(0.03, 0.08) * rem
                agt_share = (1.0 - baseline_share - ts_share - upa_share
                             - hol_share - evt_share - aff_share - cal_share)
                rows.append({
                    "upazila_id": uid,
                    "product_id": p["product_id"],
                    "period": base_period,
                    "horizon_days": horizon,
                    "created_at": datetime.now(),
                    "F_P50": f50,
                    "F_P75": f75,
                    "F_P90": f90,
                    "IW": round(f90 - f50, 1),
                    "obs_count": int(rng.integers(30, 365)),
                    "is_cold_start": False,
                    "generated_at": datetime.now(),
                    "reconciled": True,
                    "delta_baseline": round(f50 * baseline_share, 1),
                    "delta_ts": round(f50 * ts_share, 1),
                    "delta_upazila": round(f50 * upa_share, 1),
                    "delta_holiday": round(f50 * hol_share, 1),
                    "delta_event": round(f50 * evt_share, 1),
                    "delta_affinity": round(f50 * aff_share, 1),
                    "delta_calendar": round(f50 * cal_share, 1),
                    "agent_adjustment": round(f50 * agt_share, 1),
                })
    await session.execute(DemandForecast.__table__.insert(), rows)
    logger.info("seed.demand_forecasts", count=len(rows))


async def _seed_lgb_model(session) -> None:
    dummy = _DummyLgb()
    model_blob = pickle.dumps(dummy)
    rows = []
    for horizon in [1, 7, 30]:
        rows.append({
            "trained_date": _SEED_END - timedelta(days=1),
            "horizon": horizon,
            "model_blob": model_blob,
            "feature_names": dummy.feature_names_,
            "categorical_features": [],
            "cv_mae_mean": round(float(rng.uniform(8.0, 15.0)), 4),
            "cv_mae_std": round(float(rng.uniform(1.0, 3.0)), 4),
            "best_iteration": int(rng.integers(50, 200)),
            "n_features": len(dummy.feature_names_),
        })
    await session.execute(LgbModel.__table__.insert(), rows)
    logger.info("seed.lgb_model", count=len(rows))


async def _seed_pipeline_checkpoints(session) -> None:
    JOBS = [
        "daily_features", "daily_inference", "weekly_train",
        "hourly_graphrag", "daily_central_agent",
    ]
    rows = []
    for job in JOBS:
        for days_ago in range(7):
            d = _SEED_END - timedelta(days=days_ago)
            rows.append({
                "job_name": job,
                "checkpoint_date": d,
                "horizon": 0,
                "status": "completed",
                "started_at": datetime(d.year, d.month, d.day, 6, 0),
                "completed_at": datetime(d.year, d.month, d.day, 6, 30),
            })
    await session.execute(PipelineCheckpoint.__table__.insert(), rows)
    logger.info("seed.pipeline_checkpoints", count=len(rows))


async def _clean(session) -> None:
    tables = [
        "agent_signals", "graphrag_cache", "pipeline_checkpoints",
        "monitoring_imputation_stats", "lgb_model",
        "demand_forecasts", "feature_store", "recsys_scores",
        "inventory_state", "transactions",
        "rejection_log", "delivery_costs",
    ]
    for t in tables:
        await session.execute(text(f"TRUNCATE TABLE {t} CASCADE"))
    await session.execute(text("DELETE FROM customers"))
    await session.execute(text("DELETE FROM products"))
    await session.execute(text("DELETE FROM nodes"))
    logger.info("seed.clean", tables=tables)


async def seed_all(drop: bool = False, clean: bool = False, batch: int = 50000, months: int | None = None) -> None:
    global _SEED_START, _SEED_DAYS
    if months:
        _SEED_START = date(_SEED_END.year, _SEED_END.month, 1) - timedelta(days=months * 30)
        if _SEED_START < date(2024, 6, 1):
            _SEED_START = date(2024, 6, 1)
    _SEED_DAYS = (_SEED_END - _SEED_START).days

    async with get_session() as session:
        if clean:
            await _clean(session)
            return
        if drop:
            await _clean(session)
        _build_nodes()
        logger.info("seed.start")
        await _seed_nodes(session)
        await _seed_products(session)
        await _seed_customers(session)
        logger.info("seed.nodes_products_customers_done")
        txn = await _seed_transactions(session, batch)
        logger.info("seed.txns_done", count=txn)
        await _seed_inventory(session)
        await _seed_recsys(session)
        await _seed_demand_forecasts(session)
        await _seed_lgb_model(session)
        await _seed_pipeline_checkpoints(session)
        logger.info("seed.done")


async def seed_dashboard() -> None:
    """Seed only dashboard tables (demand_forecasts, lgb_model, pipeline_checkpoints, inventory_state)
    from existing nodes/products in the database. Does not truncate or re-seed raw data."""
    global ALL_NODE_IDS, NODE_TO_DISTRICT, PRODUCTS_DATA
    async with get_session() as session:
        nodes_r = await session.execute(text("SELECT node_id, district FROM nodes"))
        rows = nodes_r.all()
        ALL_NODE_IDS = [r[0] for r in rows]
        NODE_TO_DISTRICT = {r[0]: r[1] for r in rows}
        prods_r = await session.execute(text("SELECT product_id, name, category, base_price, holding_cost, base_demand, cv_error FROM products"))
        PRODUCTS_DATA = [dict(r._mapping) for r in prods_r]
        logger.info("seed.dashboard.loaded", nodes=len(ALL_NODE_IDS), products=len(PRODUCTS_DATA))
        await session.execute(text("TRUNCATE TABLE inventory_state CASCADE"))
        await session.execute(text("TRUNCATE TABLE demand_forecasts CASCADE"))
        await session.execute(text("TRUNCATE TABLE lgb_model CASCADE"))
        await session.execute(text("TRUNCATE TABLE pipeline_checkpoints CASCADE"))
        await _seed_inventory(session)
        await _seed_demand_forecasts(session)
        await _seed_lgb_model(session)
        await _seed_pipeline_checkpoints(session)
        logger.info("seed.dashboard.done")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Bangladesh-wide demand data")
    parser.add_argument("--drop", action="store_true", help="Drop existing data before seeding")
    parser.add_argument("--clean", action="store_true", help="Only clean all data, skip seeding")
    parser.add_argument("--batch", type=int, default=50000, help="Rows per insert batch")
    parser.add_argument("--months", type=int, default=None,
                        help="Generate only N months of data (default: 24 months)")
    parser.add_argument("--small", action="store_true",
                        help="Shorthand for --months 6")
    parser.add_argument("--dashboard", action="store_true",
                        help="Only seed dashboard tables from existing data")
    args = parser.parse_args()

    if args.clean:
        asyncio.run(seed_all(clean=True))
        return

    if args.dashboard:
        asyncio.run(seed_dashboard())
        return

    m = args.months or (6 if args.small else None)
    asyncio.run(seed_all(drop=args.drop, batch=args.batch, months=m))


if __name__ == "__main__":
    main()
