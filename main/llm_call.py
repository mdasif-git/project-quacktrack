import requests



# curl http://localhost:1234/api/v1/chat \
#   -H "Content-Type: application/json" \
#   -d '{
#     "model": "google/gemma-3-4b",
#     "system_prompt": "You are a helpful assistant whose responsibility is to identify parts of a transaction from a bank statemtent email and extract the transaction details in a structured format. You will be provided with the email content and you need to identify the following details: 1. Transaction Type= Credit, Debit or None 2. Amount 3. Account Number 4. Date & Time 5. Transaction Info.",
#     "input": "What is your favorite color?"
# }'
url = "http://localhost:1234/api/v1/chat"
payload = {
    "model": "google/gemma-3-4b",
    "input": "what do you understand from this text? <start>01-01-2026 Dear Md Asif, Here's the summary of your transaction: Amount Debited: INR 20.00 Account Number: XX1424 Date & Time: 01-01-26, 11:57:39 IST Transaction Info: UPI/P2M/635875871662/ABUL HASAN GAZI If this transaction was not initiated by you: To block UPI: SMS BLOCKUPI <Customer ID> to +919951860002 from your registered mobile number. Call us at: 18001035577 (Toll Free) 18604195555 (Charges Applicable) Always open to help you. Regards, Axis Bank Ltd. ****This is a system generated communication and does not require signature. **** E003598217_09_2024 Reach us at: CHAT WEB Support Mobile app INTERNET BANKING WHATSAPP BRANCH LOCATOR Copyright Axis Bank Ltd. All rights reserved. Terms & Conditions apply. Please do not share your Internet Banking details, such as user ID/password or your Credit/Debit Card number/CVV/OTP with anyone, either over phone or through email. RBI never deals with individuals for Savings Account, Current Account, Credit Card, Debit Card, etc. Don't be victim to such offers coming to you on phone or email in the name of RBI. Do not click on Links from unknown/unsecure Sources that seek your confidential information. This email is confidential. It may also be legally privileged. If you are not the addressee, you may not copy, forward, disclose or use any part of it. Internet communications cannot be guaranteed to be timely, secure, error or virus-free. The sender does not accept liability for any errors or omissions. We maintain strict security standards and procedures to prevent unauthorised access to information about you. Know more >><end>"
}
Headers = {"Content-Type": "application/json"}
response = requests.post(url, json=payload, headers=Headers)
print(response.text)