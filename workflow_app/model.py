"""Asks any model behind an OpenAI-compatible chat API."""
import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ModelError(ValueError):
    """The model gave no usable answer. The message is safe to show and never holds the provider's own words."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


REASONS = {
    401: 'The AI service refused the API key.',
    403: 'The AI service refused the API key.',
    404: 'The AI service does not know this address or model.',
    429: 'The AI service says a limit was reached.',
}


class Model:
    def __init__(self, url, name, key='', timeout=100):
        self.url = url + '/chat/completions'
        self.name = name
        self.key = key
        self.timeout = timeout
        self.refused_image = False
        self.opener = build_opener(NoRedirect())

    def ask(self, prompt, image=None):
        """Models that only read text refuse a picture, so they get the same question again without it."""
        session = str(uuid4())
        if image:
            try:
                return self.send([{'type':'text','text':prompt},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,' + image}}], session)
            except ModelError as error:
                if error.status in (None, 401, 403, 429):
                    raise
                self.refused_image = True
        return self.send(prompt, session)

    def send(self, content, session):
        """Some services refuse a request without a session ID, which must be the same for a whole conversation."""
        headers = {'Content-Type':'application/json','User-Agent':'Workbench/1.0','X-Session-Id':session}
        if self.key:
            headers['Authorization'] = 'Bearer ' + self.key
        try:
            request = Request(self.url, data=json.dumps({'model':self.name,'messages':[{'role':'user','content':content}]}).encode(), method='POST', headers=headers)
            with self.opener.open(request, timeout=self.timeout) as response:
                answer = json.loads(response.read(1_000_000))['choices'][0]['message']['content']
        except HTTPError as error:
            raise ModelError(REASONS.get(error.code, f'The AI service answered with error {error.code}.'), error.code) from None
        except (OSError, HTTPException):
            raise ModelError('The AI service could not be reached.') from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelError('This address does not answer like an OpenAI-compatible service.') from None
        if not isinstance(answer, str) or not answer.strip():
            raise ModelError('The AI model gave an empty answer.')
        return answer
