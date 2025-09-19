# This script imports from your 'app.py' file
from app import app, db

# Use the app context to create the database tables
with app.app_context():
    print("Creating database tables...")
    db.create_all()
    print("Database tables created successfully!")