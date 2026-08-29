import os

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, login_required, lookup, usd, validate_shares, validate_symbol

# Configure application
app = Flask(__name__)

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///finance.db")

@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/")
@login_required
def index():
    """Show portfolio of stocks the user currently owns, plus cash and total value."""

    # Select stocks > 0 to filter out sold stocks
    stocks = db.execute(
          "Select symbol,sum(shares) as shares from  purchase where user_id = ? Group by symbol having sum(shares) > 0",
           session["user_id"])

    cash = db.execute("Select cash from users where id=?", session["user_id"])[0]["cash"]
    # Initialize current_cash to users leftover cash, excluding stock holdings
    current_cash = cash

    #Fetch name and price of stock, calculate users current_cash cash by adding each stock holding
    for row in stocks:
        stock = lookup(row["symbol"])
        row["name"] = stock["name"]
        row["price"] = stock["price"]
        row["total"] = row["shares"] * stock["price"]
        current_cash += row["total"]

    return render_template('index.html', stocks=stocks, cash=cash, current_cash=current_cash)


@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of a stock if the symbol is valid and the user can afford it."""

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        symbol = request.form.get("symbol")
        shares = request.form.get("shares")

        # Reject invalid stock symbols and shares
        symbol_error = validate_symbol(symbol)
        if symbol_error:
            return symbol_error

        shares_error = validate_shares(shares)
        if shares_error:
            return shares_error

        # Retrieve current shares stock price and users current_cash
        shares = int(shares)
        stock  = lookup(symbol)
        price  = stock["price"]
        cash   = db.execute("Select cash from users where id=?", session["user_id"])[0]["cash"]

        # Ensure user can afford desired stock
        if cash < (price * shares):
            return apology(f"You cannot afford the {shares} at the {shares * price}", 400)
        else:
            db.execute("Insert into purchase (user_id, symbol, name, shares, price) VALUES(?, ?, ?, ?, ?)",
                       session["user_id"], stock["symbol"], stock["name"], shares, stock["price"])

            # Record the purchase and deduct cash owed
            db.execute("Update users set cash= ? where id= ?",
                       cash - (price * shares), session["user_id"])
            flash('Bought!')
            return redirect("/")

    return render_template("buy.html")


@app.route("/history")
@login_required
def history():
    """Show every buy and sell as stored in purchase"""

    rows = db.execute("Select * from purchase where user_id=?", session["user_id"])
    return render_template("history.html", rows=rows)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        # Ensure username was submitted
        if not request.form.get("username"):
            return apology("must provide username", 403)

        # Ensure password was submitted
        elif not request.form.get("password"):
            return apology("must provide password", 403)

        # Query database for username
        rows = db.execute(
            "Select * from users where username = ?", request.form.get("username"))

        # Ensure username exists and password is correct
        if len(rows) != 1 or not check_password_hash(rows[0]["hash"], request.form.get("password")):
            return apology("Invalid username and/or password", 403)

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]

        # Redirect user to home page
        return redirect("/")

    # User reached route via GET (as by clicking a link or via redirect)
    else:
        return render_template("login.html")


@app.route("/logout")
def logout():
    """Log user out"""

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    return redirect("/")


@app.route("/quote", methods=["GET", "POST"])
@login_required
def quote():
    """Look up a stock's current price by symbol."""

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        quote = lookup(request.form.get("symbol"))

    #If quote is valid; display stock price
        if quote:
            return render_template("quoted.html", quote=quote)
        return apology("Invalid Symbol", 400)

    return render_template("quote.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        confirmation = request.form.get("confirmation")

        # Ensure username was submitted
        if not username:
            return apology("Username not submmitted", 400)

        # Ensure password was submitted
        elif not password:
            return apology("Password is not entered", 400)
        #Ensure confirmation was submitted
        elif not confirmation:
            return apology("Confirmation is not entered", 400)

        #Ensure password matches confirmation
        elif password != confirmation:
            return apology("Password and Confirmation do not match", 400)

        # Insert username and hashed password into finance.db, given no username duplicates exist
        try:
            db.execute(
            "Insert into users(username,hash) values(?,?)",
            request.form.get("username"), generate_password_hash(request.form.get("password")))
        except ValueError:
            return apology("Username already exists", 400)


        return redirect("/")

    return render_template("register.html")


@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    """Sell shares the user already owns"""

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        symbol = request.form.get("symbol")
        shares = request.form.get("shares")

       # Reject invalid stock symbols and shares
        symbol_error = validate_symbol(symbol)
        if symbol_error:
            return symbol_error

        shares_error = validate_shares(shares)
        if shares_error:
            return shares_error

        shares = int(shares)

        # Check how many shares the user owns
        owned = db.execute(
            "Select sum(shares) as shares from purchase where user_id = ? and symbol = ?",session["user_id"], symbol)

        # Ensure user owns adequate shares
        if not owned[0]["shares"] or owned[0]["shares"] < shares:
            return apology("Not enough shares", 400)

        # Retreive current stock price
        stock = lookup(symbol)
        price = stock["price"]

        cash = db.execute("Select cash from users where id = ?",session["user_id"])[0]["cash"]

        # Insert sales as a negative value
        db.execute(
            "Insert into purchase (user_id, symbol, name, shares, price) VALUES(?, ?, ?, ?, ?)",session["user_id"],stock["symbol"],stock["name"],-shares,price)

        # Add sale amount to user's cash
        db.execute(
            "Update users set cash = ? where id = ?",cash + (shares * price),session["user_id"])


        flash("Sold!")
        return redirect("/")

    # Query for stock symbols
    symbols = db.execute(
    "Select symbol from purchase where user_id = ? group by symbol having sum(shares) > 0",session["user_id"])

    return render_template("sell.html", symbols=symbols)

