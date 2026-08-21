from typing import Any


def appointment_to_dict(appointment: Any) -> dict[str, Any]:
    return {
        "id": str(appointment.id),
        "tenant_id": str(appointment.tenant_id),
        "business_id": str(appointment.business_id),
        "customer_id": str(appointment.customer_id),
        "doctor_id": str(appointment.doctor_id),
        "service_id": str(appointment.service_id),
        "status": appointment.status,
        "start_at": appointment.start_at,
        "end_at": appointment.end_at,
        "confirmation_code": appointment.confirmation_code,
    }
