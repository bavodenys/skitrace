from flask import Flask, render_template, request
from functions import process_gpx_file
import os
from vercel_kv import KV

if "KV_REST_API_URL" in os.environ:
    kv = KV( url=os.environ["KV_URL"],
             rest_api_url=os.environ["KV_REST_API_URL"],
             rest_api_token=os.environ["KV_REST_API_TOKEN"],
             rest_api_read_only_token=os.environ["KV_REST_API_READ_ONLY_TOKEN"] )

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

