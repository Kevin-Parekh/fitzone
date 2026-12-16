"""Desktop entry point for the FitZone web app."""
from fitzone_app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
