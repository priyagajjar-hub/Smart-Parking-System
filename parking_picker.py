import cv2
import pickle

# The size of your boxes (matches your main.py)
width, height = 55, 95

# Load existing coordinates if they exist
try:
    with open('CarParkPos', 'rb') as f:
        posList = pickle.load(f)
except:
    posList = []

def mouseClick(events, x, y, flags, params):
    # Left Click: Add a new parking box
    if events == cv2.EVENT_LBUTTONDOWN:
        posList.append((x, y))
        
    # Right Click: Delete an existing box
    if events == cv2.EVENT_RBUTTONDOWN:
        for i, pos in enumerate(posList):
            x1, y1 = pos
            if x1 < x < x1 + width and y1 < y < y1 + height:
                posList.pop(i)

    # Save the coordinates immediately
    with open('CarParkPos', 'wb') as f:
        pickle.dump(posList, f)

# Read the first frame directly from the video
cap = cv2.VideoCapture('parking_video.mp4')
success, img = cap.read()

if not success:
    print("❌ ERROR: Could not read 'parking_video.mp4'. Check the file name!")
    exit()

# 🚨 THE FIX: Force the frame to a laptop-friendly size so coordinates lock perfectly
img = cv2.resize(img, (1280, 720))

while True:
    # Make a fresh copy of the frame every loop so boxes don't smear
    img_copy = img.copy()
    
    # Draw all saved rectangles
    for pos in posList:
        cv2.rectangle(img_copy, pos, (pos[0] + width, pos[1] + height), (255, 0, 255), 2)

    # Show the window and listen for mouse clicks
    cv2.imshow("Draw Boxes Here", img_copy)
    cv2.setMouseCallback("Draw Boxes Here", mouseClick)
    
    # Press 'q' to save and exit
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break
        
cap.release()
cv2.destroyAllWindows()