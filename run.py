"""Dev/prod entry: `python run.py` (gunicorn: `gunicorn -w1 -b 0.0.0.0:8080 'run:app'`)."""
from counterbalance.web import create_app
app = create_app()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=False)
