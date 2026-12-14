from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.http import HttpResponseRedirect
from django.shortcuts import redirect


class LoginView(DjangoLoginView):
    def form_invalid(self, form):
        messages.error(self.request, "Thông tin đăng nhập chưa đúng. Vui lòng thử lại.")
        return HttpResponseRedirect(self.request.get_full_path())


@login_required
def home(request):
    return redirect("documents:shipment_import")
