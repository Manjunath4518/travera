import os
import google.generativeai as genai
import requests
import markdown
import json
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# --- App Setup and Configuration ---
load_dotenv()
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///../instance/site.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# --- Database Model Definition ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(100), nullable=False)

    def set_password(self, password):
        self.password = generate_password_hash(password, method='pbkdf2:sha256')

    def check_password(self, password):
        return check_password_hash(self.password, password)

# --- User Loader for Flask-Login ---
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Gemini API Configuration ---
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

# --- Authentication Routes (Login, Signup, Logout) ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()

        if not user or not user.check_password(password):
            flash('Please check your login details and try again.')
            return redirect(url_for('login'))
        
        login_user(user, remember=True)
        return redirect(url_for('index'))
        
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        email = request.form.get('email')
        name = request.form.get('name')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()

        if user:
            flash('Email address already exists.')
            return redirect(url_for('signup'))

        new_user = User(email=email, name=name)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        flash('Account created successfully! Please log in.')
        return redirect(url_for('login'))

    return render_template('signup.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# --- Main Planner Routes (Now Protected) ---
@app.route('/')
@login_required
def index():
    return render_template('index.html', name=current_user.name)

@app.route('/generate', methods=['POST'])
@login_required
def generate_itinerary():
    print("\n--- Received new request ---")
    try:
        data = request.get_json()
        city = data.get('city')
        duration = data.get('duration')
        interests = data.get('interests')
        budget = data.get('budget')
        model = genai.GenerativeModel('gemini-1.5-flash-latest')
        
        print("1. Calling Gemini for the main guide...")
        guide_prompt = f"""
        You are an expert travel planner. Create a comprehensive travel guide for a trip to {city} for {duration} days, for a traveler with interests in {interests} on a {budget} budget.
        **CRITICAL REQUIREMENT:**
        You MUST format each day within the itinerary using a specific Markdown heading. The heading for each day MUST strictly follow the format `## Day X: [A Title for the Day]`, where X is the day number.
        **EXAMPLE OF CORRECT FORMAT:**
        ## Day 1: Arrival and Old City Exploration
        ## Day 2: Forts and Palaces
        Do not deviate from this `## Day X:` format for the daily itinerary headings.
        Now, create the guide with these sections:
        ## Day-by-Day Itinerary
        (Use the required heading format here for each day of the plan)
        ## Must-Try Local Foods
        (List local foods here)
        ## Restaurant Suggestions
        (List restaurants based on the '{budget}' budget)
        ## Hotel Recommendations
        (List hotels based on the '{budget}' budget)
        """
        guide_response = model.generate_content(guide_prompt)
        guide_markdown = guide_response.text
        print("-> Main guide generated.")

        print("2. Calling Gemini for landmark JSON...")
        landmark_prompt = f"""
        Based on the travel itinerary below, identify the single most iconic, photo-worthy landmark or location mentioned for each day.
        Provide your response as a valid JSON object where the key is the day (e.g., "Day 1") and the value is the landmark name (e.g., "Eiffel Tower").
        Example: {{"Day 1": "Colosseum", "Day 2": "Vatican City", "Day 3": "Trevi Fountain"}}
        Itinerary:
        {guide_markdown}
        """
        landmark_response = model.generate_content(landmark_prompt)
        json_str = landmark_response.text.strip().replace('```json', '').replace('```', '')
        print(f"-> Gemini Landmark JSON response: {json_str}")
        
        try:
            day_landmark_map = json.loads(json_str)
        except json.JSONDecodeError:
            print("❗️ Error: Failed to decode JSON from Gemini. No images can be fetched.")
            day_landmark_map = {}

        day_images = {}
        print("\n3. Starting Unsplash Image Fetch...")
        UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY")
        for day, landmark in day_landmark_map.items():
            if not landmark:
                print(f"   - Skipping {day} as landmark is null.")
                continue
            print(f"   - Searching for '{landmark}, {city}' for {day}...")
            url = f"https://api.unsplash.com/search/photos"
            params = {"query": f"{landmark} {city}", "per_page": 1, "orientation": "landscape", "client_id": UNSPLASH_ACCESS_KEY}
            try:
                response = requests.get(url, params=params)
                print(f"   -> Unsplash API Status: {response.status_code}")
                if response.status_code == 200:
                    results = response.json()['results']
                    if results:
                        day_images[day] = results[0]['urls']['regular']
                        print(f"   ✅ Found image for {day}")
                    else:
                        print(f"   ❌ No image results for '{landmark}, {city}'")
                elif response.status_code == 401:
                    print("   🔴 ERROR 401: Unauthorized. Your Unsplash API key is invalid or missing.")
                else:
                    print(f"   🔴 Unsplash API returned an error: {response.status_code}")
            except requests.exceptions.RequestException as e:
                print(f"   🔴 Network error calling Unsplash: {e}")
        print("--- Finished Unsplash Image Fetch ---\n")

        print("4. Preparing final data for frontend...")
        guide_html = markdown.markdown(guide_markdown)
        sorted_day_keys = sorted(day_landmark_map.keys(), key=lambda x: int(x.split(' ')[1]))
        image_url_list = [day_images.get(day) for day in sorted_day_keys if day_images.get(day)]
        print(f"-> Sorted image URL list created with {len(image_url_list)} images.")
        
        return jsonify({'fullGuideHtml': guide_html, 'imageUrls': image_url_list})

    except Exception as e:
        print(f"!!! An unexpected error occurred: {e}")
        return jsonify({"error": "An internal server error occurred."}), 500

# --- Main Execution Block ---
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)