from .models import CompanyProfile


def company(request):
    """Makes `company` (name, logo...) available in every template."""
    return {"company": CompanyProfile.load()}
