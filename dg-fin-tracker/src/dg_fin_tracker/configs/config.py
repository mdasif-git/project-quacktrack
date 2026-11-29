import os
from pathlib import Path
from dotenv import load_dotenv
import logging
load_dotenv()

# Gmail Configuration
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

# Data Paths
DATA_LANDING_PATH = Path(os.getenv("DATA_LANDING_PATH"))
DATA_INGESTION_PATH = Path(os.getenv("DATA_INGESTION_PATH"))
DATA_ARCHIVE_PATH = Path(os.getenv("DATA_ARCHIVE_PATH"))
DUCKDB_PATH = os.getenv("DUCKDB_PATH")
EXTERNAL_SCHEMA = os.getenv("EXTERNAL_SCHEMA")


# Define templates
BANK_CONFIGS = {
    "AXIS": [
        {
            "trigger": lambda text: "Credit Card Transaction" in text,
            "category": "DEBIT",
            "sub_type": "CREDIT CARD",
            "pattern": r"Transaction Amount:\s*INR\s*(?P<amount>[\d,.]+)\s*Merchant Name:\s*(?P<info>.*?)\s*Axis Bank"
        },
        {
            "trigger": lambda text: "has been debited" in text,
            "category": "DEBIT",
            "sub_type": "BANK",
            "pattern": r"debited with INR\s*(?P<amount>[\d,.]+)\s*on\s*[\d\-\s:]+IST\s*by\s*(?P<info>.+?)\.*$"
        },
        {
            "trigger": lambda text: "XX1424 has been credited" in text,
            "category": "CREDIT",
            "sub_type": "BANK",
            "pattern": r"credited with INR\s*(?P<amount>[\d,.]+)\s*on\s*[\d\-\s:]+IST\s*by\s*(?P<info>.+?)\.*$"
        },
        {
            "trigger" : lambda text: "Thank you for using your credit card no. XX4017" in text,
            "category" : "DEBIT",
            "sub_type" : "CREDIT CARD",
            "pattern" : r"for INR\s*(?P<amount>[\d,.]+)\s*at\s*(?P<info>.+?)\s*on\s*(\d{2}-\d{2}-\d{4}\s*\d{2}:\d{2}:\d{2})"
        },
        {
            "trigger": lambda text: "UPI" in text and "Debited" in text,
            "category": "DEBIT",
            "sub_type": "UPI",
            "pattern": r"Amount Debited:\s*INR\s*(?P<amount>[\d,.]+).*?Transaction Info:\s*(?P<info>.*)"
        },
        {
            "trigger": lambda text: "AUTOPAY" in text or "debited with" in text,
            "category": "DEBIT",
            "sub_type": "AUTOPAY",
            "pattern": r"debited with\s*INR\s*(?P<amount>[\d,.]+).*?by\s*(?P<info>.*?)\.To check"
        },
        {
            "trigger": lambda text: "credited with" in text,
            "category": "CREDIT",
            "sub_type": "NULL",
            "pattern": r"credited with\s*INR\s*(?P<amount>[\d,.]+).*?by\s*(?P<info>.*?)\.\s*To check"
        }
    ],
    "HDFC" : [
        {
            "trigger" : lambda text : "has been debited" in text,
            "category" : "DEBIT",
            "sub_type" : "BANK",
            "pattern" : r"Rs\.(?P<amount>[\d,.]+)\s*has been debited from account\s*[\*]*\s*\d+\s*(?P<info>.+?)\s*on\s*[\d\-]+"
        },
        {
            "trigger" : lambda text : "is successfully credited" in text,
            "category" : "CREDIT",
            "sub_type" : "BANK",
            "pattern" : r"Rs\.\s*(?P<amount>[\d,.]+)\s*is successfully credited to your account\s*[\*]*\s*\d+\s*(?P<info>.+?)\s*on\s*[\d\-]+"
        },
        {
            "trigger" : lambda text : "Thank you for using your HDFC Bank Credit Card" in text,
            "category" : "DEBIT",
            "sub_type" : "CREDIT CARD",
            "pattern" : r"Credit Card ending\s*\d+\s*for Rs\s*(?P<amount>[\d,.]+)\s*at\s*(?P<info>.+?)\s*on\s*[\d\-]+"
        },
        {
            "trigger" : lambda text : "Thank you for using your HDFC Bank Debit Card" in text,
            "category" : "DEBIT",
            "sub_type" : "DEBIT CARD",
            "pattern" : r"Debit Card ending\s*\d+\s*(?:for ATM withdrawal\s*)?for Rs\s*(?P<amount>[\d,.]+)\s*(?:in\s*\w+\s*)?at\s*(?P<info>.+?)\s*on\s*[\d\-]+"
        }
        
    ],
    "ICICI" : [
        {
            "trigger" : lambda text : "Your ICICI Bank Credit Card XX3008 has been used for a transaction" in text,
            "category" : "DEBIT",
            "sub_type" : "CREDIT CARD",
            "pattern" : r"transaction of INR\s*(?P<amount>[\d,.]+)\s*on\s*.+?(?:;|at)\s*[\d:]+\.\s*Info:\s*(?P<info>.+?)\."
        }
    ]
}

# Logging Configuration
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Configure root logger (critical: must happen before any logger.getLogger calls)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),  # Output to terminal/stdout
    ],
)

logger = logging.getLogger(__name__)


# Deterministic Categorization & Canonical Entity Mapping
TAXONOMY_RULES = [
    # 1. SALARY
    {
        "category": "salary",
        "expense_type": "INCOME",
        "pattern": r"(?i)(SALARY|SALA\b|IRON MOUNTAIN S/BY|JP MORGA|INFOSYS|WIPRO|TCS)",
        "canonical": "Salary / Employer",
    },
    # 2. DIVIDENDS
    {
        "category": "dividends",
        "expense_type": "INCOME",
        "pattern": r"(?i)(ACH-CR-.*DIV|TATAPOWERDIV|TPOWERDIV|CESC INT Div|COAL INDIA.*NACH|INDIAN RAILWAY CATE)",
        "canonical": "Dividend / Corporate Action",
    },
    # 3. INVESTMENTS
    {
        "category": "investments",
        "expense_type": "INVESTMENT",
        "pattern": r"(?i)(Indian Clearing Cor|TataMutual|Tata Mutual Fund|GROWW|ZERODHA|KOTAK MAH\.|NIPPON|HDFC MUTUAL|MUTUAL FUND|BSE|NSE|SECURITIES|PPF|NPS)",
        "canonical": "Investments & Capital Markets",
    },
    # 4. CREDIT CARD TRANSFER (Bill Repayments)
    {
        "category": "credit card transfer",
        "expense_type": "TRANSFER",
        "pattern": r"(?i)(CreditCard Payment|Amazon Pay Credit C|AUTOBPay/CreditCard|CC PAYMENT|CRED.*PAYMENT|BILLDESK.*CREDIT)",
        "canonical": "Credit Card Bill Payment",
    },
    # 5. ATM WITHDRAWAL
    {
        "category": "atm withdrawl",
        "expense_type": "TRANSFER",
        "pattern": r"(?i)(ATM-WDL|ATM WDL|CASH WDL|NFS/ATM|E-NET ATM)",
        "canonical": "ATM Cash Withdrawal",
    },
    # 6. ELECTRICITY
    {
        "category": "electricity",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(Calcutta Electricit|CESC|WBSEDCL|West Bengal State E|Bangalore Electrici|BESCOM|A M ELECTRIC|billdesk.*cesc|billdesk\.electricity)",
        "canonical": "Electricity Board",
    },
    # 7. WIFI / INTERNET (Broadband & Telecom)
    {
        "category": "wifi/internet",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(ALLIANCE NET|Alliance Broadband|ACT FIBER|AIRTEL BROADBAND|Jio Prepaid|Jio Mobil|JIO Postpaid|RELIANCE JIO|VI PREPAID|VODAFONE)",
        "canonical": "Broadband & Telecom",
    },
    # 8. FUEL
    {
        "category": "fuel",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(Bharat Petr|Bharat Petroleum|BPCL|INDIAN OIL|IOCL|HPCL|HINDUSTAN PETROLEUM|SHELL|Vriddhii Fuels|Sai vishnu petro|BP Petrol Pump)",
        "canonical": "Fuel Station",
    },
    # 9. TRAVEL
    {
        "category": "travel",
        "expense_type": "EXPENSE",
        "pattern": (
            r"(?i)(olacabs|uber|rapido|quickride|redbus|irctc|makemytrip|goibibo|yatra|"
            r"metro"
            r" rail|bmtc|toll|fastag|flight|airline|autorent|auto\s*rent|royalbison|"
            r"auto\s*service|automobile|auto\s*glass)"
        ),
        "canonical": "Travel & Vehicle Rental",
    },
    # 10. MEDICAL
    {
        "category": "medical",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(PHARMACY|PHARMA|APOLLO|FRANK ROSS|LENSKART|ALO EYE CARE|THE APOLLO CLINIC|LIVGASTRO|HOSPITAL|CLINIC|DIAGNOSTIC|AROGYO|MEDICINE|NETMEDS|1MG|DR\s|DENTAL)",
        "canonical": "Healthcare & Medical",
    },
    # 11. ENTERTAINMENT
    {
        "category": "entertainment",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(TIMEZONE|PVR|INOX|BOOKMYSHOW|NETFLIX|PRIME VIDEO|HOTSTAR|SPOTIFY|YOUTUBE PREM|SONYLIV|ZEE5)",
        "canonical": "Entertainment & OTT",
    },
    # 12. SHOPPING
    {
        "category": "shopping",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(AMAZON(?!.*PAY CREDIT)|AMZN|FLIPKART|MYNTRA|AJIO|MEESHO|TATA CLiQ|ZARA|H&M|DECATHLON|RETAIL|CROMA|RELIANCE DIGITAL)",
        "canonical": "Shopping & E-Commerce",
    },
    # 13. FOOD & DINING
    {
        "category": "food",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(SWIGGY|ZOMATO|BUNDL TECH|EATCLUB|UDUPI|SHANTHI SAGAR|KABAB|RESTAURANT|HOTEL|BAKERY|SWEETS|TEA STALL|CAFE|BURGER KING|MCDONALD|DOMINO|CHOWDESHWARI|SIGANDOOR|KRISHNA FOOD|GOUTAMS|NAWAZISH)",
        "canonical": "Food & Dining",
    },
    # Household Expenses (Domestic maintenance & appliance/furniture rentals)
    {
        "category": "household expenses",
        "expense_type": "EXPENSE",
        "pattern": (
            r"(?i)(LAUNDRY|DRY CLEAN|URBAN COMPANY|URBANCLAP|MAID|COOK|HOUSEKEEPING|"
            r"PLUMBER|CARPENTER|ELECTRICIAN|HARDWARE|PEST CONTROL|APARTMENT|"
            r"SOCIETY MAINTENANCE|MAINTENANCE|RENTMOJO|RENTOMOJO)"
        ),
        "canonical": "Household Maintenance & Rental",
    },
    # 15. CREDIT CARD EXPENSES (Direct Card Annual / Service Charges)
    {
        "category": "credit card expenses",
        "expense_type": "EXPENSE",
        "pattern": r"(?i)(ANNUAL FEE|FINANCE CHARGE|LATE PAYMENT FEE|CARD RENEWAL)",
        "canonical": "Credit Card Charges",
    },
    # 16. Groceries
    {
    "category": "groceries",
    "expense_type": "EXPENSE",
    "pattern": (
        r"(?i)(BLINKIT|ZEPTO|INSTAMART|BIGBASKET|DMART|MUDI|MUDI STORES|"
        r"MINA MUDI|SADDAM MUDI|FRUIT|SANTU FRUIT|VEGETABLE|DAILY FRESH|"
        r"COMMODUM|MILK|COUNTRY DELIGHT|SUPERMARKET|PROVISION STORE|"
        r"GROCERY|GROCERIES|CHICKEN CENTR|CHICKEN SHOP|FISH AND MUT|MEAT)"
    ),
    "canonical": "Groceries & Daily Needs",
    }
]