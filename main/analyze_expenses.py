import duckdb
import ollama


conn = duckdb.connect('D:/projects/project-quacktrack/data/duck_db/tmp_db')
res = conn.execute("""
select * from expenses_tbl where month='Aug';
""").df()

input_text = res.to_json(orient='records')

response = ollama.chat(
    model="gemma:7b",
    messages=[
        {"role": "system", "content": "You are an expert financial analyst."},
        {"role": "user", "content": f"Analyze the following expenses data and provide a summary of key insights, trends, and any anomalies you observe. The currency is Indian rupee(INR): {input_text}"}
    ])
print(response['message']['content'])


