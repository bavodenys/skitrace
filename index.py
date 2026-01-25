from flask import Flask, render_template, request, redirect, session
from urllib.parse import urlencode
from functions import process_gpx_file, get_ski_activities, process_streams, streams_to_gpx
import requests
import os
app = Flask(__name__)

app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret")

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
        session["access_token"] = access_token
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


@app.route("/activity")
def activity_detail():
    activity_id = request.args.get("id")
    if not activity_id:
        return "Missing activity ID", 400

    access_token = session.get("access_token")
    if not access_token:
        return redirect("/")

    # Fetch streams
    streams_url = f"https://www.strava.com/api/v3/activities/{activity_id}/streams"
    params = {"keys": "latlng,altitude,time", "key_by_type": "true"}
    headers = {"Authorization": f"Bearer {access_token}"}

    response = requests.get(streams_url, headers=headers, params=params)

    if response.status_code != 200:
        return f"Failed to fetch streams: {response.text}", 500

    streams = response.json()

    # Convert streams → points
    points = process_streams(streams)

    # Convert points → GPX XML
    gpx_xml = streams_to_gpx(points)

    # Now your existing GPX parser works!
    results = process_gpx_file(gpx_xml)

    return render_template("overview.html", results=results)





if __name__ == '__main__':
    app.run(debug=False)

