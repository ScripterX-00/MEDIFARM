"""
MEDIFARM - An Integrated Digital Healthcare Platform
Run this file to start the application.

Before running:
1. pip install -r requirements.txt
2. Edit .env file and set your GEMINI_API_KEY
3. python run.py
4. Open http://127.0.0.1:5000 in your browser
"""
from app import app, db, ensure_payment_columns, ensure_default_admin
from models import seed_data

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        ensure_payment_columns()
        ensure_default_admin()
        seed_data(db)
        print("=" * 55)
        print("  MEDIFARM - Integrated Digital Healthcare Platform")
        print("=" * 55)
        print("  Server running at: http://127.0.0.1:5000")
        print("  Press CTRL+C to stop")
        print("=" * 55)
    app.run(debug=True, host='0.0.0.0', port=5000)
