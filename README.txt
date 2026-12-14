AUMC CAFETERIA MANAGEMENT SYSTEM — SQE PROJECT

RUN ON WINDOWS
1. Install Python 3.10+ and tick “Add Python to PATH”.
2. Keep app.py and requirements.txt in one folder.
3. Open that folder, type cmd in the address bar, and press Enter.
4. Run: py -m pip install -r requirements.txt
5. Run: py -m streamlit run app.py
6. Open the local URL shown in the terminal (normally http://localhost:8501).

TESTS
Run: py app.py --test

FEATURES
Login/signup, salted password hashing, SQLite persistence, menu, cart, billing,
checkout, order history/tracking, profile, wallet/help information, SQE metrics
(LOC, function-level McCabe and McClure, Halstead, DRE, size metrics), Function
Point calculator, 12 documented test cases, and automated backend unit tests.

The SQLite database is created automatically beside app.py. This is a local
academic prototype; payments are counter-based and order-status advancement is
a demo control. Review metric definitions/counts with your instructor before
submitting formal SQE calculations.
