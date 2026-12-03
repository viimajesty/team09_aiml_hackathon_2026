import re, os, joblib

# Dataset reveals 15 distinct document templates (codes 01-15).
CATEGORIES = [
 "Research Paper","Conference Publication","Patent Disclosure",
 "Research Project Proposal","Faculty Grant Utilization",
 "Professor Supervision Register","PhD Research Progress",
 "MBA Academic Record","Recurring Grant Allocation",
 "Capital Grant Sanction","Official Correspondence",
 "Internship","Scholarship","BTech Project","UFM"
]
# Dataset-derived routing groups. UFM is restricted by default.
GROUPS = {
 "Research Paper":"Faculty","Conference Publication":"Faculty","Patent Disclosure":"Faculty",
 "Research Project Proposal":"Department","Faculty Grant Utilization":"Department",
 "Professor Supervision Register":"Faculty","PhD Research Progress":"Students",
 "MBA Academic Record":"Students","Recurring Grant Allocation":"Department",
 "Capital Grant Sanction":"Department","Official Correspondence":"Department",
 "Internship":"Students","Scholarship":"Students","BTech Project":"Students","UFM":"Restricted"
}
CODE_TO_CATEGORY = {
 "01":"Research Paper","02":"Conference Publication","03":"Patent Disclosure",
 "04":"Research Project Proposal","05":"Faculty Grant Utilization",
 "06":"Professor Supervision Register","07":"PhD Research Progress",
 "08":"MBA Academic Record","09":"Recurring Grant Allocation",
 "10":"Capital Grant Sanction","11":"Official Correspondence",
 "12":"Internship","13":"Scholarship","14":"BTech Project","15":"UFM"
}
MODEL_PATH=os.path.join(os.path.dirname(__file__),"classifier.joblib")

def classify_document(text):

    if os.path.exists(MODEL_PATH):
        try:
            model = joblib.load(MODEL_PATH)

            if not hasattr(model, "predict_proba"):
                raise RuntimeError(
                    "Model is not calibrated. Retrain using train_classifier.py"
                )

            pred = model.predict([text])[0]
            probabilities = model.predict_proba([text])[0]
            conf = float(max(probabilities))

            return pred, conf

        except Exception as e:
            print("Classifier error:", type(e).__name__, str(e))

