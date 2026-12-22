class NagaError(Exception):
    # A mistake in the user's .naga file. Every one needs a line number
    def __init__(self, line, message):
        super().__init__(f"error on line {line}: {message}")
        self.line = line
        self.message = message
