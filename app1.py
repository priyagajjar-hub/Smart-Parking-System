import cv2
import pickle
import numpy as np
import threading
import sqlite3
import time
import os
import io
import csv
from datetime import datetime
from flask import Flask, render_template, Response, jsonify, request, session, redirect, url_for

app = Flask(__name__)
app.secret_key = "gtu_internship_secret_key" # Secure key for sessions

# --- 1. CONFIGURATION ---
VIDEO_SOURCE = 'parking_video.mp4' 
width, height = 55, 95 

# Load coordinates
try:
    with open('CarParkPos', 'rb') as f:
        posList = pickle.load(f)
except:
    posList = []

live_stats = {"free": 0, "occupied": 0, "total": len(posList)}

# --- 2. DATABASE SETUP ---
def init_db():
    with sqlite3.connect('parking.db') as conn:
        cursor = conn.cursor()
        cursor.execute('''CREATE TABLE IF NOT EXISTS parking_logs 
            (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, free_spaces INTEGER, occupied_spaces INTEGER, total_spaces INTEGER)''')
        conn.commit()
init_db()

# --- 3. MULTI-THREADED CAMERA ---
class ThreadedCamera:
    def __init__(self, src):
        self.cap = cv2.VideoCapture(src)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS)
        if self.fps <= 0: self.fps = 30
        self.ret, self.frame = self.cap.read()
        self.running = True
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.update, args=())
        self.thread.daemon = True 
        self.thread.start()

    def update(self):
        delay = 1.0 / self.fps
        while self.running:
            time.sleep(delay)
            ret, frame = self.cap.read()
            with self.lock:
                if ret:
                    self.frame = frame
                    self.ret = True
                else:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    def get_frame(self):
        with self.lock:
            return self.ret, self.frame

camera = ThreadedCamera(VIDEO_SOURCE)
last_logged_occupied = -1

# --- 4. IMAGE PROCESSING & DETECTION ---
def generate_frames():
    global live_stats, last_logged_occupied
    history = [[] for _ in range(len(posList))] 

    while True:
        success, img = camera.get_frame()
        if not success or img is None: continue

        img = cv2.resize(img, (1280, 720))
        imgGray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
        imgThreshold = cv2.adaptiveThreshold(imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                             cv2.THRESH_BINARY_INV, 25, 16)
        imgMedian = cv2.medianBlur(imgThreshold, 3) 
        kernel = np.ones((3, 3), np.uint8)
        imgDilate = cv2.dilate(imgMedian, kernel, iterations=4) 

        freeSpaceCounter = 0
        occupiedSpaceCounter = 0
        overlay = img.copy()

        for i, pos in enumerate(posList):
            x, y = pos
            imgCrop = imgDilate[y:y + height, x:x + width]
            count = cv2.countNonZero(imgCrop)

            history[i].append(count)
            if len(history[i]) > 10: history[i].pop(0)
            avg_count = sum(history[i]) / len(history[i])

            # 🚨 APPLIED NAME/COLOR SWAP LOGIC:
            if avg_count < 1100: 
                color = (0, 255, 0) # Green for Vacant
                freeSpaceCounter += 1
            else:
                color = (0, 0, 255) # Red for Occupied
                occupiedSpaceCounter += 1

            cv2.rectangle(overlay, pos, (pos[0] + width, pos[1] + height), color, cv2.FILLED)

        img = cv2.addWeighted(overlay, 0.4, img, 0.6, 0)
        live_stats["free"] = freeSpaceCounter
        live_stats["occupied"] = occupiedSpaceCounter

        # Database Logging
        if occupiedSpaceCounter != last_logged_occupied:
            try:
                with sqlite3.connect('parking.db') as conn:
                    cursor = conn.cursor()
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cursor.execute("INSERT INTO parking_logs (timestamp, free_spaces, occupied_spaces, total_spaces) VALUES (?, ?, ?, ?)",
                                (now, freeSpaceCounter, occupiedSpaceCounter, len(posList)))
                    conn.commit()
                last_logged_occupied = occupiedSpaceCounter
            except: pass

        ret, buffer = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

# --- 5. WEB ROUTES ---

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        if request.form['username'] == 'admin' and request.form['password'] == '1234':
            session['admin'] = True
            return redirect(url_for('history'))
        return "Invalid login. Please go back and try again."
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('admin', None)
    return redirect(url_for('index'))

@app.route('/history')
def history():
    if not session.get('admin'):
        return redirect(url_for('login'))
    with sqlite3.connect('parking.db') as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM parking_logs ORDER BY id DESC")
        rows = cursor.fetchall()
    return render_template('history.html', data=rows)

@app.route('/export_csv')
def export_csv():
    if not session.get('admin'): return redirect(url_for('login'))
    with sqlite3.connect('parking.db') as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM parking_logs ORDER BY id ASC")
        rows = cursor.fetchall()
    si = io.StringIO()
    cw = csv.writer(si)
    cw.writerow(['ID', 'Timestamp', 'Free', 'Occupied', 'Total'])
    cw.writerows(rows)
    output = Response(si.getvalue(), mimetype='text/csv')
    output.headers["Content-Disposition"] = "attachment; filename=parking_report.csv"
    return output

@app.route('/reset_db')
def reset_db():
    if not session.get('admin'): return redirect(url_for('login'))
    with sqlite3.connect('parking.db') as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM parking_logs")
        conn.commit()
    return jsonify({"status": "success", "message": "Database cleared!"})

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/stats')
def get_stats():
    return jsonify(live_stats)

if __name__ == "__main__":
    app.run(debug=False, threaded=True)