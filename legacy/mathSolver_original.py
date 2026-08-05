import os
import cv2 as cv
import mediapipe as mp
import numpy as np
import time

# Suppress TensorFlow Lite logs
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'

mp_drawing = mp.solutions.drawing_utils
mp_hands = mp.solutions.hands
hands = mp_hands.Hands(max_num_hands=2, min_detection_confidence=0.7, min_tracking_confidence=0.7)

# To find distance between two points
def euclidean_distance(p1, p2):
    return np.sqrt((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2)

# To identify gestures for different operations
def detectGesture(hand1_data, hand2_data):
    (hand1, label1), (hand2, label2) = hand1_data, hand2_data
    f1 = count_fingers(hand1, label1)
    f2 = count_fingers(hand2, label2)
    dist = euclidean_distance(hand1.landmark[8], hand2.landmark[8])
    
    if f1 == 1 and f2 == 1:
        if dist < 0.06:
            return "exit"
        return "+"
    elif (f1 == 1 and f2 == 2) or (f1 == 2 and f2 == 1):
        return "-"
    elif (f1 == 1 and f2 == 3) or (f1 == 3 and f2 == 1):
        return "*"
    elif (f1 == 1 and f2 == 4) or (f1 == 4 and f2 == 1):
        return "/"
    elif f1 == 2 and f2 == 2:
        return "del"
    elif (f1 == 1 and f2 == 5) or (f1 == 5 and f2 == 1):
        return "6"
    elif (f1 == 2 and f2 == 5) or (f1 == 5 and f2 == 2):
        return "7"
    elif (f1 == 3 and f2 == 5) or (f1 == 5 and f2 == 3):
        return "8"
    elif (f1 == 4 and f2 == 5) or (f1 == 5 and f2 == 4):
        return "9"
    elif f1 == 0 and f2 == 0:
        return "="
    elif f1 == 5 and f2 == 5:
        return "clear"
    return None

# Count the fingers that are up
def count_fingers(hand_landmarks, label):
    tip_ids = [4, 8, 12, 16, 20]
    fingers = []

    if label == "Left":
        fingers.append(1 if hand_landmarks.landmark[tip_ids[0]].x > hand_landmarks.landmark[tip_ids[0] - 1].x else 0)
    else:
        fingers.append(1 if hand_landmarks.landmark[tip_ids[0]].x < hand_landmarks.landmark[tip_ids[0] - 1].x else 0)

    for i in range(1, 5):
        fingers.append(1 if hand_landmarks.landmark[tip_ids[i]].y < hand_landmarks.landmark[tip_ids[i] - 2].y else 0)

    return fingers.count(1)

# Initializing variables
last_update_time = 0
delay = 1.25
expression = ""
res = ""

# Start webcam
cap = cv.VideoCapture(0)

if not cap.isOpened():
    print("❌ Error: Could not open webcam.")
    exit()

print("✅ Webcam started. Show gestures...")

while True:
    success, image = cap.read()
    if not success:
        print("❌ Failed to grab frame from webcam.")
        break

    image = cv.flip(image, 1)
    img_rgb = cv.cvtColor(image, cv.COLOR_BGR2RGB)
    result = hands.process(img_rgb)
    current_time = time.time()
    hand_data = []

    if result.multi_hand_landmarks and result.multi_handedness:
        for hand_landmarks, hand_handedness in zip(result.multi_hand_landmarks, result.multi_handedness):
            label = hand_handedness.classification[0].label
            hand_data.append((hand_landmarks, label))
            mp_drawing.draw_landmarks(image, hand_landmarks, mp_hands.HAND_CONNECTIONS)

        if len(hand_data) == 1:
            hand_landmarks, label = hand_data[0]
            fingers_up = count_fingers(hand_landmarks, label)
            if fingers_up in [0, 1, 2, 3, 4, 5] and current_time - last_update_time > delay:
                expression += str(fingers_up)
                last_update_time = current_time

        if len(hand_data) == 2:
            gesture = detectGesture(hand_data[0], hand_data[1])
            if gesture:
                print(f"🔍 Gesture detected: {gesture}")

            if gesture == "clear":
                expression = ""
                res = ""
                print("🧼 Cleared screen.")

            elif gesture == "exit":
                print("👋 Exit gesture detected. Closing app.")
                break

            elif gesture and current_time - last_update_time > delay:
                if gesture == "del":
                    expression = expression[:-1]
                elif gesture == "=":
                    try:
                        res = str(eval(expression))
                        print(f"🧮 Expression evaluated: {expression} = {res}")
                    except:
                        res = "Error"
                        print("❗ Error evaluating expression.")
                else:
                    expression += gesture
                last_update_time = current_time

    cv.putText(image, f'Expr: {expression}', (10, 50), cv.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
    cv.putText(image, f'Result: {res}', (10, 100), cv.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 2)
    cv.imshow("Math Solver", image)

    key = cv.waitKey(1) & 0xFF
    if key == ord('q') or key == 27:
        print("🛑 Quit key pressed.")
        break
    elif key == ord('c'):
        print("🧹 Screen manually cleared.")
        expression = ""
        res = ""

cap.release()
cv.destroyAllWindows()
print("✅ Program closed.")
