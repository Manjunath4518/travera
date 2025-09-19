import os
from dotenv import load_dotenv

print("--- Starting environment check ---")

# Try to load the .env file
if load_dotenv():
    print(".env file was found.")
else:
    print("ERROR: .env file was NOT found in this directory.")

# Read the specific key
unsplash_key = os.getenv("UNSPLASH_ACCESS_KEY")

print(f"The Unsplash key I found is: {unsplash_key}")
print("--- Check complete ---")