from flask import Flask, render_template, request, redirect
from urllib.parse import urlencode
from functions import process_gpx_file, get_ski_activities
import requests
import os
app = Flask(__name__)

#Defines
api_url = "https://www.strava.com/api/v3/"
auth_url = "https://www.strava.com/oauth/authorize?"
MY_STRAVA_CLIENT_ID = os.environ.get('STRAVA_CLIENT_ID', None)
MY_STRAVA_CLIENT_SECRET = os.environ.get('STRAVA_CLIENT_SECRET', None)
STRAVA_REDIRECT_URI = 'https://skitrace-pied.vercel.app/'

@app.route('/',methods = ['GET'])
def home():
    state = request.args.get('state', None)
    if state == 'strava_ski':
        code = request.args.get('code', None)
        payload = {
            'client_id': MY_STRAVA_CLIENT_ID,
            'client_secret': MY_STRAVA_CLIENT_SECRET,
            'code': code,
            'grant_type': 'authorization_code'
        }
        # Request for a more permanent access token
        access_token = requests.post("https://www.strava.com/oauth/token", data=payload).json()['access_token']
        activities = get_ski_activities(access_token)
        return render_template('strava_activities.html', activities=activities)
    else:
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

@app.route("/strava_auth")
def strava_authentication():
   param = {
      'client_id': MY_STRAVA_CLIENT_ID,
      'redirect_uri': STRAVA_REDIRECT_URI,
      'approval_prompt': 'auto',
      'response_type': 'code',
      'scope': 'activity:read_all',
      'state': 'strava_ski'
   }
   # Make authentication url and redirect to Strava authentication page
   url = auth_url + urlencode(param)
   return redirect(url)

if __name__ == '__main__':
    app.run(debug=False)

