class ResponsePolicy:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Validate Host even on routes that never need to build an absolute URI.
        request.get_host()
        response = self.get_response(request)
        response["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; media-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        if not request.path.startswith("/assets/"):
            response["Cache-Control"] = "no-store"
        return response
