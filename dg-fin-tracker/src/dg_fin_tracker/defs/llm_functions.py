import pandas as pd
import json
import numpy as np
import re
from datetime import datetime
import requests
from dagster import Failure

def merchant_extraction(context, prompt, input_text):
    """
    Extracts merchant information from transaction information in refined table
    """
    url = "http://localhost:1234/api/v1/models"
    target_model_key="gemma-4-e4b-it"
    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        
        data = response.json()
        # Extract all loaded model keys
        loaded_models = [m.get('key') for m in data.get('data', [])] # Note: LM Studio usually wraps in 'data' or 'models'
        
        # In your output, the list was under "models", let's be safe:
        if not loaded_models:
            loaded_models = [m.get('key') for m in data.get('models', [])]

        if target_model_key not in loaded_models:
            raise Failure(
                description=f"Model '{target_model_key}' is not loaded in LM Studio.",
                metadata={"loaded_models": str(loaded_models), "target": target_model_key}
            )
            
        context.log.info(f"Health Check Passed: {target_model_key} is active.")
        payload = {
            "model": "gemma-4-e4b-it",
            "temperature": 0.2,
            "system_prompt": prompt,
            "input": input_text
        }
        response = requests.post("http://localhost:1234/api/v1/chat", json=payload)
        model_resp_dict = response.json()
        op_dict = json.loads(model_resp_dict['output'][0]['content'])
        return op_dict
    except requests.exceptions.ConnectionError:
        raise Failure("LM Studio server is not running. Please start the local server on port 1234.")
    except Exception as e:
        raise Failure(f"Unexpected error during LLM health check: {str(e)}")