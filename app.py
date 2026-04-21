from flask import Flask, render_template
from flask_session import Session
from dotenv import load_dotenv
from services.bovaep import bovaep_bp
from services.cursive_reader import cursive_reader_bp
from services.hrdc import hrdc_bp
from services.lawyer import lawyer_bp
from services.ren_firm import ren_firm_bp
from services.contact_details import contact_details_bp
from services.ren_scraper import ren_scraper_bp
from Bursa.bursa import bursa_bp
from services.kpkt import kpkt_bp
from services.register_text import register_text_bp
from services.negotiator_state import negotiator_state_bp
import os

app = Flask(__name__)
load_dotenv()
app.secret_key = os.urandom(24)

app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

app.register_blueprint(bovaep_bp, url_prefix='/bovaep')
app.register_blueprint(cursive_reader_bp, url_prefix='/cursive_reader')
app.register_blueprint(hrdc_bp, url_prefix='/hrdc')
app.register_blueprint(lawyer_bp, url_prefix='/lawyer')
app.register_blueprint(ren_firm_bp, url_prefix='/ren_firm')
app.register_blueprint(contact_details_bp, url_prefix='/contact_details')
app.register_blueprint(ren_scraper_bp, url_prefix='/ren_scraper')
app.register_blueprint(bursa_bp, url_prefix='/bursa')
app.register_blueprint(kpkt_bp, url_prefix='/kpkt')
app.register_blueprint(register_text_bp, url_prefix='/register_text')
app.register_blueprint(negotiator_state_bp, url_prefix='/negotiator_state')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/scraping')
def scraping():
    return render_template('scraping.html')

@app.route('/rag')
def rag():
    return render_template('RAG.html')

@app.route('/upload')
def upload():
    return render_template('upload.html')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5555, debug=True)
