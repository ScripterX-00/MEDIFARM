import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'medifarm-secret-key-2024-change-in-production'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///medifarm.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY') or 'YOUR_GEMINI_API_KEY_HERE'
    RAZORPAY_KEY_ID = os.environ.get('RAZORPAY_KEY_ID') or 'rzp_test_YOUR_KEY_ID'
    RAZORPAY_KEY_SECRET = os.environ.get('RAZORPAY_KEY_SECRET') or 'YOUR_RAZORPAY_KEY_SECRET'
    PAYMENT_GATEWAY = os.environ.get('PAYMENT_GATEWAY', 'auto').lower()
    PRESCRIPTION_UPLOAD_FOLDER = os.path.join(BASE_DIR, 'instance', 'prescriptions')
    ALLOWED_PRESCRIPTION_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
