from flask import Flask, render_template, request
from functions import process_gpx_file
import os
from vercel_kv import KV
print("DEBUG KV VARS:", {k: os.environ.get(k) for k in os.environ if "KV" in k})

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
        count = kv.get("overview_count")
        count = count + 1
        kv.set("overview_count", count)
    else:
        count = 0  # fallback for local development

    return render_template('overview.html', results=results, total_overviews=count)

if __name__ == '__main__':
    app.run(debug=False)

