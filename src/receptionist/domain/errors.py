class DomainError(Exception):
    code: str = "DOMAIN_ERROR"
class SlotConflict(DomainError):        code = "SLOT_CONFLICT"
class OutsideWorkingHours(DomainError): code = "OUTSIDE_WORKING_HOURS"
class OnHoliday(DomainError):           code = "ON_HOLIDAY"
class TooSoon(DomainError):             code = "TOO_SOON"           # min notice
class TooFarAhead(DomainError):         code = "TOO_FAR_AHEAD"      # max advance
class CancellationWindowExpired(DomainError): code = "CANCELLATION_WINDOW_EXPIRED"
class AppointmentNotFound(DomainError): code = "APPOINTMENT_NOT_FOUND"
class DuplicateBooking(DomainError):    code = "DUPLICATE_BOOKING"  # one-per-day
class InvalidSlot(DomainError):         code = "INVALID_SLOT"       # not offered/hold
class InvalidTransition(DomainError):   code = "INVALID_TRANSITION"
