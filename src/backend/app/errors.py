class ServiceError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)
