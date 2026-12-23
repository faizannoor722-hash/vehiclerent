"""Start VehicleRent on this computer: python run.py"""
from vehiclerent import create_app

app = create_app()

if __name__ == "__main__":
    app.run(port=5050)
