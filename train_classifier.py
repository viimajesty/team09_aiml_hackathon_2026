
import os, re, sys, argparse
from pathlib import Path
from collections import Counter

import fitz
import pytesseract
import joblib
from PIL import Image

from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, accuracy_score

from services.classifier import CODE_TO_CATEGORY, MODEL_PATH


def read_pdf(path):
    doc = fitz.open(path)
    chunks = []

    for page in doc:
        text = page.get_text("text").strip()

        if len(text) < 30:
            pix = page.get_pixmap(
                matrix=fitz.Matrix(1.5, 1.5),
                alpha=False
            )
            import io
            text = pytesseract.image_to_string(
                Image.open(io.BytesIO(pix.tobytes("png"))),
                config="--psm 6"
            )

        chunks.append(text)

    doc.close()
    return "\n".join(chunks)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", help="Folder containing mixed PDF dataset")
    args = parser.parse_args()

    texts = []
    labels = []

    for path in Path(args.dataset).rglob("*.pdf"):
        m = re.search(r"DOC-\d+-(\d{2})\.pdf$", path.name, re.I)

        if not m or m.group(1) not in CODE_TO_CATEGORY:
            continue

        try:
            text = read_pdf(str(path))

            if text.strip():
                texts.append(text)
                labels.append(CODE_TO_CATEGORY[m.group(1)])

        except Exception as e:
            print("Skipped", path.name, type(e).__name__)

    if len(texts) < 30:
        raise SystemExit("Not enough labelled PDFs found.")

    print("\nDataset distribution:")
    for category, count in sorted(Counter(labels).items()):
        print(f"{category}: {count}")

    X_train, X_test, y_train, y_test = train_test_split(
        texts,
        labels,
        test_size=0.2,
        random_state=42,
        stratify=labels
    )

    min_class_count = min(Counter(y_train).values())

    if min_class_count < 2:
        raise SystemExit(
            "Some categories have fewer than 2 training samples. "
            "More labelled PDFs are needed for probability calibration."
        )

    calibration_folds = min(3, min_class_count)

    base_model = Pipeline([
        ("tfidf", TfidfVectorizer(
            ngram_range=(1, 2),
            min_df=1,
            sublinear_tf=True
        )),
        ("svm", LinearSVC(class_weight="balanced"))
    ])

    model = CalibratedClassifierCV(
        estimator=base_model,
        method="sigmoid",
        cv=calibration_folds
    )

    print(f"\nTraining calibrated LinearSVC ({calibration_folds}-fold)...")

    model.fit(X_train, y_train)

    pred = model.predict(X_test)
    probabilities = model.predict_proba(X_test)
    confidence = probabilities.max(axis=1)

    print("\nHeld-out accuracy:",
          round(accuracy_score(y_test, pred), 4))

    print("\nClassification report:")
    print(classification_report(
        y_test,
        pred,
        zero_division=0
    ))

    print("\nConfidence statistics:")
    print("Minimum:", round(confidence.min(), 3))
    print("Maximum:", round(confidence.max(), 3))
    print("Mean:", round(confidence.mean(), 3))
    print("Median:", round(float(__import__("numpy").median(confidence)), 3))

    joblib.dump(model, MODEL_PATH)

    print("\nSaved calibrated model:", MODEL_PATH)


if __name__ == "__main__":
    main()

