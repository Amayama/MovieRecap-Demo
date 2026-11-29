import base64

from openai import OpenAI


def text_part(text):
    return {"type": "text", "text": text}


def image_part(image_path):
    data = base64.b64encode(open(image_path, "rb").read()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}


class ModelClient:
    """OpenAI-compatible chat endpoint; reads OPENAI_API_KEY / OPENAI_BASE_URL from the environment."""

    def __init__(self, model_name):
        self.client = OpenAI()
        self.model_name = model_name
        self.calls = 0

    def generate(self, system, content):
        self.calls += 1
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            response_format={"type": "json_object"},
        )
        return response.choices[0].message.content
