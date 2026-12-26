"""
Environment variables used by this app.
Names starting with __ are used only in this module.
"""

import os
import sys
import requests.certs
from linebot.v3.messaging import Configuration

# entire app
PORT = int(os.getenv('PORT', 5000))

# LINE
CHANNEL_SECRET = os.getenv('LINE_CHANNEL_SECRET', None)
__CHANNEL_ACCESS_TOKEN = os.getenv('LINE_CHANNEL_ACCESS_TOKEN', None)
if not CHANNEL_SECRET or not CHANNEL_SECRET.strip():
    print('Specify LINE_CHANNEL_SECRET as environment variable.')
    sys.exit(1)
if not __CHANNEL_ACCESS_TOKEN or not __CHANNEL_ACCESS_TOKEN.strip():
    print('Specify LINE_CHANNEL_ACCESS_TOKEN as environment variable.')
    sys.exit(1)
LINE_CONFIGURATION = Configuration(access_token=__CHANNEL_ACCESS_TOKEN)
# urllib3 retries up to 3 times by default. A reply token works only once, and LINE waits for the webhook response.
LINE_CONFIGURATION.retries = False
# Verify servers with the same CA bundle as the other API calls, without depending on the OS certificate store.
LINE_CONFIGURATION.ssl_ca_cert = requests.certs.where()
# (connect, read) seconds. The LINE SDK sets no timeout by default.
LINE_API_TIMEOUT = (5, 5)

# database
FIREBASE_PROJECT_ID = os.getenv('FIREBASE_PROJECT_ID', None)
FIREBASE_PRIVATE_KEY_ID = os.getenv('FIREBASE_PRIVATE_KEY_ID', None)
FIREBASE_PRIVATE_KEY = os.getenv('FIREBASE_PRIVATE_KEY', None)
FIREBASE_CLIENT_EMAIL = os.getenv('FIREBASE_CLIENT_EMAIL', None)
FIREBASE_CLIENT_ID = os.getenv('FIREBASE_CLIENT_ID', None)
FIREBASE_AUTH_URI = os.getenv('FIREBASE_AUTH_URI', None)
FIREBASE_TOKEN_URI = os.getenv('FIREBASE_TOKEN_URI', None)
FIREBASE_AUTH_PROVIDER_X509_CERT_URL = os.getenv('FIREBASE_AUTH_PROVIDER_X509_CERT_URL', None)
FIREBASE_CLIENT_X509_CERT_URL = os.getenv('FIREBASE_CLIENT_X509_CERT_URL', None)

# api
GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY', None)
GAS_TRANSLATE_ENDPOINT = os.getenv('GOOGLE_APP_SCRIPTS_ENDPOINT', None)
