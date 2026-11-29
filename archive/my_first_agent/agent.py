from google.adk.agents.llm_agent import Agent
from google.adk.models.lite_llm import LiteLlm
root_agent = Agent(
    model=LiteLlm(model="gemma-4-e4b-it", api_base="http://localhost:1234/api/v1/chat"),
    name='root_agent',
    description='A helpful assistant for user questions.',
    instruction='Answer user questions to the best of your knowledge',
)
