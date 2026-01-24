from flask import Flask, render_template, request
from functions import process_gpx_file
import os
from vercel_kv import KV

kv = None
if "KV_REST_API_URL" in os.environ:
    kv = KV()

app = Flask(__name__)

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/home')
def return_home():
   return render_template('home.html')

@app.route("/upload", methods=["POST"])
def upload():
    file = request.files.get("gpx_file")
    if not file:
        return "No file uploaded", 400

    results = process_gpx_file(file)
    if kv:
        kv.incr("overview_count")
        total_overviews = kv.get("overview_count")
        print("Crazy debug point")
    else:
        total_overviews = 0  # fallback for local development

    return render_template('overview.html', results=results, total_overviews=total_overviews)

if __name__ == '__main__':
    app.run(debug=False)

