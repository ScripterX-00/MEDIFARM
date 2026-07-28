# 🏥 MEDIFARM

AN INTEGRATED DIGITAL HEALTHCARE PLATFORM

 ![alt text](image_for_github/E-Pharmacy_Page_page-0001.jpg)


 ## Overview
MEDIFARM, an integrated digital healthcare platform that combines AI-powered medical assistance with essential healthcare services such as e-Pharmacy, laboratory test booking with home sample collection, and emergency ambulance services.


 ## Project Goals
 - Simplify medicine ordering through an e-pharmacy.
 - Enable home sample collection and laboratory test booking.
 - Provide AI-powered healthcare assistance.
 - Facilitate emergency ambulance coordination.

## Technology Stack
- Frontend: HTML5, CSS3, JavaScript, Bootstrap
- Template Engine: Jinja2
- Backend: Flask 3.0.0, Python 3.x
- Authentication: Flask-Login 0.6.3
- Form Handling: Flask-WTF 1.2.1
- ORM (Database Access): SQLAlchemy 3.1.1
- AI Integration: Google Gemini API
- Database: SQLite
- Security: Werkzeug 3.0.1
- Payment Gateway: Stripe 8.11.0
- Configuration Management: python-dotenv 1.0.0


## Project Structure

```text
Medi-Chat/
│
├── 📁 __pycache__/                 # Python cache files
├── 📁 image_for_github/            # README screenshots and assets
├── 📁 instance/
│   ├── medifarm.db                 # SQLite database
│   └── medifarm.sqbpro             # SQLite Browser project
│
├── 📁 static/
│   ├── css/                        # Stylesheets
│   ├── images/                     # Images and icons
│   └── js/                         # JavaScript files
│
├── 📁 templates/                   # Jinja2 HTML templates
│
├── 📄 .env                         # Environment variables (not committed)
├── 📄 .env.example                 # Sample environment configuration
├── 📄 app.py                       # Main Flask application
├── 📄 config.py                    # Application configuration
├── 📄 models.py                    # Database models
├── 📄 requirements.txt             # Python dependencies
└── 📄 run.py                       # Application entry point
```

## Installation

### Clone the Repository

```bash
git clone https://github.com/your-username/MediFarm.git
cd MediFarm
```

### Create Virtual Environment

```bash
python -m venv venv
```

### Activate Virtual Environment

**Windows**

```bash
venv\Scripts\activate
```

**Linux / macOS**

```bash
source venv/bin/activate
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Configure Environment Variables

```env
GEMINI_API_KEY=your_api_key
RAZORPAY_KEY_ID=your_key_id
RAZORPAY_KEY_SECRET=your_secret_key
```

### Run the Project

```bash
python app.py
```

## 👨‍💻 Developed By

 **G-10 | Department of Computer Science & Engineering | Future Institute of Technology**
