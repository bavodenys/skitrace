from flask import Flask, render_template, request
from functions import process_gpx_file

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
    return render_template('overview.html', results=results)

if __name__ == '__main__':
    app.run(debug=False)

