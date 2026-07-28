from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone = db.Column(db.String(15), nullable=True)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    orders = db.relationship('PharmacyOrder', backref='user', lazy=True)
    lab_bookings = db.relationship('LabBooking', backref='user', lazy=True)
    ambulance_requests = db.relationship('AmbulanceRequest', backref='user', lazy=True)
    chat_messages = db.relationship('ChatMessage', backref='user', lazy=True)


class Medicine(db.Model):
    __tablename__ = 'medicines'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    brand = db.Column(db.String(100))
    category = db.Column(db.String(100))
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, default=0)
    image_url = db.Column(db.String(300))
    requires_prescription = db.Column(db.Boolean, default=False)


class PharmacyOrder(db.Model):
    __tablename__ = 'pharmacy_orders'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    items = db.Column(db.Text, nullable=False)  # JSON string
    total_amount = db.Column(db.Float, nullable=False)
    delivery_address = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(50), default='pending')  # pending, confirmed, shipped, delivered
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    estimated_delivery = db.Column(db.String(100))
    payment_status = db.Column(db.String(30), default='pending')  # pending, paid, failed
    payment_method = db.Column(db.String(30), default='online')  # upi, card, cod
    razorpay_order_id = db.Column(db.String(200), nullable=True)
    razorpay_payment_id = db.Column(db.String(200), nullable=True)
    prescription_file = db.Column(db.String(255), nullable=True)


class LabTest(db.Model):
    __tablename__ = 'lab_tests'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100))
    description = db.Column(db.Text)
    price = db.Column(db.Float, nullable=False)
    duration = db.Column(db.String(50))  # e.g., "2-4 hours"
    home_collection = db.Column(db.Boolean, default=True)
    fasting_required = db.Column(db.Boolean, default=False)


class LabBooking(db.Model):
    __tablename__ = 'lab_bookings'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    test_id = db.Column(db.Integer, db.ForeignKey('lab_tests.id'), nullable=False)
    booking_date = db.Column(db.String(50), nullable=False)
    booking_time = db.Column(db.String(50), nullable=False)
    collection_type = db.Column(db.String(20))  # home / lab
    address = db.Column(db.Text)
    status = db.Column(db.String(50), default='scheduled')
    amount = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    payment_status = db.Column(db.String(30), default='pending')  # pending, paid, failed
    razorpay_order_id = db.Column(db.String(200), nullable=True)
    razorpay_payment_id = db.Column(db.String(200), nullable=True)

    test = db.relationship('LabTest', backref='bookings')


class AmbulanceRequest(db.Model):
    __tablename__ = 'ambulance_requests'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    patient_name = db.Column(db.String(100), nullable=False)
    contact_number = db.Column(db.String(15), nullable=False)
    pickup_address = db.Column(db.Text, nullable=False)
    emergency_type = db.Column(db.String(100))
    status = db.Column(db.String(50), default='dispatched')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    ambulance_number = db.Column(db.String(20))
    driver_name = db.Column(db.String(100))
    driver_contact = db.Column(db.String(15))
    payment_status = db.Column(db.String(30), default='pending')  # pending, paid, failed
    razorpay_order_id = db.Column(db.String(200), nullable=True)
    razorpay_payment_id = db.Column(db.String(200), nullable=True)
    service_charge = db.Column(db.Float, default=500.0)


class ChatMessage(db.Model):
    __tablename__ = 'chat_messages'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    message = db.Column(db.Text, nullable=False)
    response = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def seed_data(db):
    """Seed initial medicines and lab tests if tables are empty."""
    if Medicine.query.count() == 0:
        medicines = [
            Medicine(name='Paracetamol 500mg', brand='Calpol', category='Pain Relief',
                     description='Effective for fever and mild to moderate pain.', price=25.0, stock=100, image_url='paracetamol.jpeg' ),
            Medicine(name='Amoxicillin 250mg', brand='Amoxil', category='Antibiotics',
                     description='Antibiotic used to treat bacterial infections.', price=85.0, stock=50,
                     requires_prescription=True, image_url='Amoxycillin.jpeg'),
            Medicine(name='Cetirizine 10mg', brand='Zyrtec', category='Allergy',
                     description='Antihistamine for allergy relief.', price=45.0, stock=80, image_url='Cetrizine.jpeg'),
            Medicine(name='Omeprazole 20mg', brand='Prilosec', category='Gastric',
                     description='Reduces stomach acid for heartburn relief.', price=60.0, stock=70, image_url='Omeprazole.jpeg'),
            Medicine(name='Metformin 500mg', brand='Glucophage', category='Diabetes',
                     description='Controls blood sugar levels in type 2 diabetes.', price=35.0, stock=60, image_url='Metformin.webp',
                     requires_prescription=True),
            Medicine(name='Atorvastatin 10mg', brand='Lipitor', category='Cholesterol',
                     description='Lowers cholesterol and reduces risk of heart disease.', price=95.0, stock=40, image_url='Atorvastatin.webp',
                     requires_prescription=True),
            Medicine(name='Vitamin C 500mg', brand='Limcee', category='Vitamins',
                     description='Boosts immunity and promotes skin health.', price=20.0, stock=150, image_url= 'VitaminC.avif'),
            Medicine(name='Azithromycin 500mg', brand='Zithromax', category='Antibiotics',
                     description='Antibiotic for respiratory and skin infections.', price=120.0, stock=30,
                     requires_prescription=True, image_url = 'Azithromycin.jpg'),
            Medicine(name='Ibuprofen 400mg', brand='Brufen', category='Pain Relief',
         description='Relieves pain, inflammation, and fever.', price=40.0, stock=90,
         image_url='Ibuprofen.jfif'),

Medicine(name='Pantoprazole 40mg', brand='Pantocid', category='Gastric',
         description='Treats acidity, GERD, and stomach ulcers.', price=75.0, stock=65,
         image_url='Pantoprazole.jpg'),

Medicine(name='Dolo 650mg', brand='Dolo', category='Pain Relief',
         description='Provides relief from fever, headache, and body pain.', price=35.0, stock=120,
         image_url='Dolo650.webp'),

Medicine(name='Montelukast 10mg', brand='Montair', category='Allergy',
         description='Prevents allergy symptoms and helps control asthma.', price=110.0, stock=55,
         requires_prescription=True, image_url='Montelukast.jfif'),

Medicine(name='Amlodipine 5mg', brand='Amlong', category='Blood Pressure',
         description='Helps control high blood pressure and chest pain.', price=55.0, stock=75,
         requires_prescription=True, image_url='Amlodipine.jpeg'),

Medicine(name='Levothyroxine 50mcg', brand='Eltroxin', category='Thyroid',
         description='Used to treat hypothyroidism by replacing thyroid hormone.', price=90.0, stock=45,
         requires_prescription=True, image_url='Levothyroxine.webp'),

Medicine(name='ORS Powder', brand='Electral', category='Hydration',
         description='Replenishes fluids and electrolytes lost due to dehydration.', price=25.0, stock=200,
         image_url='ORS.avif'),

Medicine(name='Cough Syrup 100ml', brand='Benadryl', category='Cough & Cold',
         description='Provides relief from dry cough and throat irritation.', price=95.0, stock=70,
         image_url='Benadryl2.jpg'),

         Medicine(name='Aspirin 75mg', brand='Ecosprin', category='Heart Health',
         description='Helps prevent blood clots and reduces the risk of heart attack and stroke.',
         price=30.0, stock=100, requires_prescription=True, image_url='Aspirin.avif'),

Medicine(name='Losartan 50mg', brand='Losar', category='Blood Pressure',
         description='Treats high blood pressure and protects kidney function.',
         price=85.0, stock=60, requires_prescription=True, image_url='Losartan.jpg'),

Medicine(name='Telmisartan 40mg', brand='Telma', category='Blood Pressure',
         description='Controls hypertension and reduces cardiovascular risk.',
         price=110.0, stock=55, requires_prescription=True, image_url='Telmisartan.jpg'),

Medicine(name='Rosuvastatin 10mg', brand='Crestor', category='Cholesterol',
         description='Lowers LDL cholesterol and triglyceride levels.',
         price=140.0, stock=45, requires_prescription=True, image_url='Rosuvastatin.webp'),

Medicine(name='Glibenclamide 5mg', brand='Daonil', category='Diabetes',
         description='Helps lower blood sugar levels in type 2 diabetes.',
         price=40.0, stock=70, requires_prescription=True, image_url='Glibenclamide.webp'),

Medicine(name='Insulin Glargine', brand='Lantus', category='Diabetes',
         description='Long-acting insulin for blood sugar control.',
         price=850.0, stock=30, requires_prescription=True, image_url='InsulinGlargine.jpg'),

Medicine(name='Albendazole 400mg', brand='Zentel', category='Deworming',
         description='Treats intestinal worm infections.',
         price=18.0, stock=140, image_url='Albendazole.webp'),

Medicine(name='Fluconazole 150mg', brand='Forcan', category='Antifungal',
         description='Treats fungal infections of the skin and body.',
         price=65.0, stock=75, requires_prescription=True, image_url='Fluconazole.webp'),

Medicine(name='Clotrimazole Cream', brand='Candid', category='Antifungal',
         description='Topical cream for fungal skin infections.',
         price=95.0, stock=90, image_url='Clotrimazole.webp'),

Medicine(name='Salbutamol Inhaler', brand='Asthalin', category='Respiratory',
         description='Provides quick relief from asthma and wheezing.',
         price=180.0, stock=50, requires_prescription=True, image_url='Salbutamol.png'),

Medicine(name='Budesonide Inhaler', brand='Budecort', category='Respiratory',
         description='Prevents asthma symptoms by reducing airway inflammation.',
         price=320.0, stock=35, requires_prescription=True, image_url='Budesonide.jfif'),

Medicine(name='Ondansetron 4mg', brand='Ondem', category='Nausea',
         description='Prevents nausea and vomiting.',
         price=55.0, stock=80, requires_prescription=True, image_url='Ondansetron.webp'),

Medicine(name='Domperidone 10mg', brand='Domstal', category='Digestive Health',
         description='Relieves nausea, vomiting, and gastric discomfort.',
         price=48.0, stock=90, requires_prescription=True, image_url='Domperidone.png'),

Medicine(name='Loperamide 2mg', brand='Imodium', category='Digestive Health',
         description='Controls diarrhea by slowing bowel movements.',
         price=32.0, stock=100, image_url='Loperamide.webp'),

Medicine(name='Diclofenac 50mg', brand='Voveran', category='Pain Relief',
         description='Relieves pain and inflammation in muscles and joints.',
         price=58.0, stock=75, requires_prescription=True, image_url='Diclofenac.webp'),

Medicine(name='Naproxen 250mg', brand='Naprosyn', category='Pain Relief',
         description='Used to treat arthritis, muscle pain, and menstrual cramps.',
         price=72.0, stock=65, requires_prescription=True, image_url='Naproxen.webp'),

Medicine(name='Calcium + Vitamin D3', brand='Shelcal', category='Supplements',
         description='Supports bone strength and calcium absorption.',
         price=210.0, stock=120, image_url='Shelcal.webp'),

Medicine(name='Iron + Folic Acid Tablets', brand='Autrin', category='Supplements',
         description='Treats and prevents iron deficiency anemia.',
         price=95.0, stock=110, image_url='Autrin.avif'),

Medicine(name='Multivitamin Tablets', brand='Supradyn', category='Vitamins',
         description='Daily multivitamin supplement for overall health.',
         price=180.0, stock=130, image_url='Supradyn.jfif'),

Medicine(name='Nasal Spray', brand='Otrivin', category='Cold & Flu',
         description='Provides quick relief from nasal congestion.',
         price=120.0, stock=85, image_url='Otrivin.avif'),
        ]
        db.session.bulk_save_objects(medicines)

    if LabTest.query.count() == 0:
        tests = [
            LabTest(name='Complete Blood Count (CBC)', category='Blood Test',
                    description='Measures different components of blood.', price=299.0, duration='4-6 hours',
                    home_collection=True, fasting_required=False),
            LabTest(name='Blood Glucose Fasting', category='Diabetes',
                    description='Measures fasting blood sugar levels.', price=149.0, duration='2-4 hours',
                    home_collection=True, fasting_required=True),
            LabTest(name='Lipid Profile', category='Heart Health',
                    description='Measures cholesterol and triglyceride levels.', price=499.0, duration='4-6 hours',
                    home_collection=True, fasting_required=True),
            LabTest(name='Thyroid Function Test (T3/T4/TSH)', category='Thyroid',
                    description='Evaluates thyroid gland function.', price=699.0, duration='6-8 hours',
                    home_collection=True, fasting_required=False),
            LabTest(name='Liver Function Test (LFT)', category='Liver',
                    description='Assesses liver health and function.', price=599.0, duration='4-6 hours',
                    home_collection=True, fasting_required=True),
            LabTest(name='COVID-19 RT-PCR Test', category='Infection',
                    description='Detects COVID-19 virus.', price=999.0, duration='24 hours',
                    home_collection=True, fasting_required=False),
            LabTest(name='Urine Routine Examination', category='Kidney',
                    description='Checks kidney function and urinary tract.', price=199.0, duration='2-3 hours',
                    home_collection=True, fasting_required=False),
            LabTest(name='HbA1c Test', category='Diabetes',
                    description='3-month average blood sugar measurement.', price=349.0, duration='4-6 hours',
                    home_collection=True, fasting_required=False),

            LabTest(name='Vitamin D Test', category='Vitamins',
        description='Measures Vitamin D levels to assess bone health and deficiency.',
        price=799.0, duration='6-8 hours',
        home_collection=True, fasting_required=False),

LabTest(name='Kidney Function Test (KFT)', category='Kidney',
        description='Evaluates kidney function by measuring urea, creatinine, and electrolytes.',
        price=649.0, duration='4-6 hours',
        home_collection=True, fasting_required=False),

LabTest(name='Dengue NS1 Antigen Test', category='Infection',
        description='Detects early dengue virus infection.',
        price=899.0, duration='6-12 hours',
        home_collection=True, fasting_required=False),

LabTest(name='Vitamin B12 Test', category='Vitamins',
        description='Measures Vitamin B12 levels to diagnose deficiency and anemia.',
        price=849.0, duration='6-8 hours',
        home_collection=True, fasting_required=False),
        ]
        db.session.bulk_save_objects(tests)

    db.session.commit()
