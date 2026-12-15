"""
Trained diagnosis model.

  catalog.py    root causes the model can recognise: mechanism, actions, consequences
  features.py   readings + daily history + fault-code history -> feature vector (shared by training and inference)
  simulator.py  synthetic vehicle histories used as training data
  train.py      python -m app.ml.train   -> models/diagnosis_model.joblib + models/metrics.json
  predictor.py  loads the trained model and turns its outputs into a diagnosis + prognosis
"""
