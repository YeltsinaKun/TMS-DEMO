from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone

DEMO_SHIPMENTS = [
    {
        "reference": "TMS-2048",
        "route": "Hà Nội → Đà Nẵng",
        "carrier": "Vận tải Bắc Nam",
        "status": "Đang vận chuyển",
        "eta": "Hôm nay, 16:30",
    },
    {
        "reference": "TMS-2047",
        "route": "TP. Hồ Chí Minh → Cần Thơ",
        "carrier": "Mekong Express",
        "status": "Chờ lấy hàng",
        "eta": "Hôm nay, 14:00",
    },
    {
        "reference": "TMS-2046",
        "route": "Hải Phòng → Hà Nội",
        "carrier": "Đông Dương Logistics",
        "status": "Đã giao",
        "eta": "Hôm nay, 09:15",
    },
]

DEMO_ACTIVITY = [
    {"title": "TMS-2048 rời kho Hà Nội", "detail": "Tài xế Nguyễn Minh · 10 phút trước"},
    {"title": "TMS-2047 đã được xác nhận", "detail": "Mekong Express · 32 phút trước"},
    {"title": "TMS-2046 giao hàng thành công", "detail": "Có chữ ký người nhận · 1 giờ trước"},
]


class LoginView(DjangoLoginView):
    def form_invalid(self, form):
        messages.error(self.request, "Thông tin đăng nhập chưa đúng. Vui lòng thử lại.")
        return HttpResponseRedirect(self.request.get_full_path())


@login_required
def dashboard(request):
    return render(
        request,
        "core/dashboard.html",
        {
            "shipments": DEMO_SHIPMENTS,
            "activity": DEMO_ACTIVITY,
            "updated_at": timezone.localtime(),
        },
    )


@login_required
def dashboard_activity(request):
    return render(
        request,
        "core/partials/activity.html",
        {
            "activity": DEMO_ACTIVITY,
            "updated_at": timezone.localtime(),
        },
    )
