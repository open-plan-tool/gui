# from bootstrap_modal_forms.generic import BSModalCreateView
import datetime
import io
import json
import math
import tempfile
import traceback
import zipfile
from pathlib import Path

from dashboard.helpers import fetch_user_projects
from dashboard.models import FancyResults
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import CharField, Count, ExpressionWrapper, F, Func, Q
from django.db.models import FloatField as DBFloatField
from django.db.models import IntegerField as DBIntegerField
from django.db.models.functions import NullIf
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.http.response import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import get_template, render_to_string
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods
from epa.settings import (
    EZP_GET_URL,
    MVS_GET_URL,
    MVS_LP_FILE_URL,
    MVS_SA_GET_URL,
    SHOW_MVS,
)
from jsonview.decorators import json_view

from projects.decorators import (
    user_has_edit_rights,
    user_has_read_rights,
    user_is_owner,
)
from projects.helpers import PARAMETERS, format_scenario_for_mvs, parse_input_timeseries
from projects.models import (
    ASSET_MAPPING,
    Asset,
    AssetChangeTracker,
    AssetType,
    Bus,
    Comment,
    ConnectionLink,
    COPCalculator,
    EconomicData,
    MaxEmissionConstraint,
    MinDOAConstraint,
    MinRenewableConstraint,
    NZEConstraint,
    ParameterChangeTracker,
    Project,
    Scenario,
    SensitivityAnalysis,
    Simulation,
    Timeseries,
    UseCase,
)

from .constants import (
    ASSET_VERBOSE_NAMES,
    DONE,
    ERROR,
    MAX_STEP,
    MODIFIED,
    PENDING,
    STEP_LIST,
)
from .forms import *
from .requests import (
    ezp_simulation_request,
    fetch_ezp_simulation_results,
    fetch_mvs_sa_results,
    fetch_mvs_simulation_results,
    mvs_sensitivity_analysis_request,
    mvs_simulation_request,
    parse_ezp_results,
    parse_mvs_results,
)
from .scenario_topology_helpers import (
    NodeObject,
    handle_asset_form_post,
    handle_bus_form_post,
    load_project_from_dict,
    load_scenario_from_dict,
    load_scenario_topology_from_db,
    update_deleted_objects_from_database,
)
from .services import (
    excuses_design_under_development,
    get_selected_scenarios_in_cache,
    send_feedback_email,
)

logger = logging.getLogger(__name__)


def has_invalid_dp_results(scenario_id):
    if isinstance(scenario_id, int):
        scenario_id = [scenario_id]
    qs = Simulation.objects.filter(scenario_id__in=scenario_id).annotate(
        dp_results_type=Func(
            F("dp_results"),
            function="jsonb_typeof",
            output_field=CharField(),
        )
    )
    if qs.filter(dp_results__isnull=True).exists():
        return "reset"
    if qs.filter(dp_results_type="string").exists():
        return "reparse"

    return ""


@login_required
@require_http_methods(["GET", "POST"])
def timeseries_dashboard(request, ts_id=None):
    timeseries_upload_form = TimeseriesModelForm(require_file=True)

    # POST request (upload new timeseries)
    if request.POST:
        form = TimeseriesModelForm(request.POST, request.FILES, require_file=True)
        if form.is_valid():
            new_timeseries = form.save(commit=False)
            new_timeseries.user = request.user

            uploaded_file = form.cleaned_data.get("timeseries_file")
            if uploaded_file:
                uploaded_file.seek(0)
                new_timeseries.values = parse_input_timeseries(uploaded_file)

            new_timeseries.save()

            context = timeseries_build_context(request, ts_id=new_timeseries.id)
            context["timeseries_upload_form"] = timeseries_upload_form
            table_html = render_to_string(
                "asset/timeseries_table.html", context, request
            )
            details_html = render_to_string(
                "asset/timeseries_detail_panel.html", context, request
            )
            summary_html = render_to_string(
                "asset/timeseries_summary.html", context, request
            )
            return JsonResponse(
                {
                    "success": True,
                    "form_html": render_to_string(
                        "asset/timeseries_upload_form.html",
                        {"form": timeseries_upload_form},
                        request=request,
                    ),
                    "table_html": table_html,
                    "details_html": details_html,
                    "summary_html": summary_html,
                }
            )
        else:
            timeseries_upload_form = form
            return JsonResponse(
                {
                    "success": False,
                    "form_html": render_to_string(
                        "asset/timeseries_upload_form.html",
                        {"form": form},
                        request=request,
                    ),
                }
            )

    # GET request (page first render & reload, table refreshs when filtering, detail panel refresh when selecting)
    context = timeseries_build_context(request)
    context["timeseries_upload_form"] = timeseries_upload_form

    if ts_id is not None:
        try:
            selected_timeseries = (
                context["timeseries_list"].defer(None).get(pk=ts_id, user=request.user)
            )
            context["selected_timeseries"] = selected_timeseries
            context["timeseries_edit_form"] = TimeseriesModelForm(
                instance=selected_timeseries
            )

            values = selected_timeseries.values
            zero_or_missing = sum(
                1
                for v in values
                if v is None or (isinstance(v, float) and math.isnan(v)) or v == 0
            )
            if values:
                context["annual_total"] = sum(values)
                context["mean"] = round(sum(values) / len(values), 3)
                context["peak"] = max(values)
                context["zero_or_missing"] = zero_or_missing

        except Timeseries.DoesNotExist:
            pass

    if request.headers.get("HX-Request") == "true":
        table_html = render_to_string("asset/timeseries_table.html", context, request)
        details_html = render_to_string(
            "asset/timeseries_detail_panel.html", context, request
        )
        summary_html = render_to_string(
            "asset/timeseries_summary.html", context, request
        )
        return HttpResponse(table_html + details_html + summary_html)
    return render(request, "asset/timeseries_dashboard.html", context)


def timeseries_build_context(request, ts_id=None):
    timeseries_qs = timeseries_sort_and_filter(request)
    all_timeseries_qs = Timeseries.objects.filter(user=request.user).exclude(
        ts_type="scalar"
    )

    if ts_id is not None:
        try:
            selected_timeseries = timeseries_qs.defer(None).get(
                pk=ts_id, user=request.user
            )
        except Timeseries.DoesNotExist:
            selected_timeseries = None
    else:
        selected_timeseries = timeseries_qs.defer(None).first()

    existing_lengths = (
        all_timeseries_qs.annotate(
            points_count=Func(
                F("values"), function="cardinality", output_field=DBIntegerField()
            )
        )
        .values_list("points_count", flat=True)
        .order_by("points_count")
        .distinct()
    )
    existing_asset_types = (
        all_timeseries_qs.exclude(asset_type__isnull=True)
        .values_list("asset_type", flat=True)
        .order_by()
        .distinct()
    )

    existing_scenarios = (
        all_timeseries_qs.exclude(scenario__isnull=True)
        .values_list("scenario__id", "scenario__name")
        .order_by()
        .distinct()
    )
    context = {
        "timeseries_list": timeseries_qs,
        "selected_timeseries": selected_timeseries,
        "timeseries_edit_form": TimeseriesModelForm(instance=selected_timeseries),
        "warning_boxes": {
            "timeseries_delete": _(
                "Are you sure? This will delete the selected timeseries from all scenarios it is currently used in."
            ),
        },
        "existing_lengths": existing_lengths,
        "existing_asset_types": existing_asset_types,
        "asset_type_options": [
            (asset_type, ASSET_VERBOSE_NAMES.get(asset_type, asset_type))
            for asset_type in existing_asset_types
        ],
        "custom_timeseries_types": [
            (custom_type, ASSET_VERBOSE_NAMES.get(custom_type, custom_type))
            for custom_type in CUSTOM_TIMESERIES_FORMS
        ],
        "existing_scenarios": existing_scenarios,
        "selected_length": request.GET.get("length"),
        "selected_asset_type": request.GET.get("asset_type"),
        "selected_scenario": request.GET.get("scenario"),
    }
    return context


# Helper for annual total
HOURS_PER_YEAR = 8760


class ArraySum(Func):
    template = "(SELECT SUM(elem) FROM unnest(%(expressions)s) AS elem)"


def timeseries_sort_and_filter(request):
    """
    Looks for all the timeseries owned by user and with timeseries type = scalar. Then sorts those
    for name and id. If the request contains filter parameters, uses these to filter the timeseries.
    Filter parameters can only be accessed from request.GET since POST requests contain confusing form data.

    Function accessable for all the timeseries views so that sorting and filtering always applies in the same way.

    Args:
        request: Django HttpRequest (needed for Parameters) either GET or POST

    Returns:
        QuerySet: timeseries queryset thats sorted and filtered
    """
    timeseries_qs = (
        Timeseries.objects.filter(Q(user=request.user) & ~Q(ts_type="scalar"))
        .annotate(
            points_count=Func(
                F("values"), function="cardinality", output_field=DBIntegerField()
            )
        )
        .annotate(project_count=Count("scenario__project", distinct=True))
        .annotate(
            annual_total=ExpressionWrapper(
                ArraySum(F("values"), output_field=DBFloatField())
                * HOURS_PER_YEAR
                / NullIf(F("points_count"), 0),
                output_field=DBFloatField(),
            )
        )
        .order_by("name", "id")
    )

    # apply filters if excisting
    params = request.GET

    selected_length = params.get("length")
    selected_asset_type = params.get("asset_type")
    selected_scenario = params.get("scenario")

    if selected_asset_type:
        timeseries_qs = timeseries_qs.filter(asset_type=selected_asset_type)
    if selected_length:
        timeseries_qs = timeseries_qs.filter(values__len=int(selected_length))
    if selected_scenario:
        timeseries_qs = timeseries_qs.filter(scenario__id=selected_scenario)

    sort = params.get("sort")
    direction = params.get("dir")

    sort_fields = {
        "name": "name",
        "asset_type": "asset_type",
        "scenario": "scenario_id",
        "points": "points_count",
        "annual_total": "annual_total",
    }

    if sort in sort_fields:
        field = F(sort_fields[sort])
        if direction == "desc":
            ordering = field.desc(nulls_last=True)
        else:
            ordering = field.asc(nulls_first=True)
        timeseries_qs = timeseries_qs.order_by(ordering, "id")

    return timeseries_qs.defer("values")


@login_required
@require_http_methods(["GET", "POST"])
def timeseries_edit(request, ts_id):
    timeseries = get_object_or_404(Timeseries, id=ts_id)

    if timeseries.user != request.user:
        raise PermissionDenied

    if request.method == "GET":
        form = TimeseriesModelForm(instance=timeseries)
        return render(request, "asset/timeseries_edit_form.html", {"form": form})

    if request.POST:
        form = TimeseriesModelForm(request.POST, request.FILES, instance=timeseries)
        if form.is_valid():
            updated_timeseries = form.save(commit=False)

            uploaded_file = form.cleaned_data.get("timeseries_file")
            if uploaded_file:
                updated_timeseries.values = parse_input_timeseries(uploaded_file)

            updated_timeseries.save()

            context = timeseries_build_context(request, ts_id=ts_id)
            context["form"] = TimeseriesModelForm(instance=updated_timeseries)
            table_html = render_to_string(
                "asset/timeseries_table.html", context, request
            )
            details_html = render_to_string(
                "asset/timeseries_detail_panel.html", context, request
            )
            form_html = render_to_string(
                "asset/timeseries_edit_form.html", context, request
            )
            summary_html = render_to_string(
                "asset/timeseries_summary.html", context, request
            )
            return JsonResponse(
                {
                    "success": True,
                    "form_html": form_html,
                    "table_html": table_html,
                    "details_html": details_html,
                    "summary_html": summary_html,
                }
            )
        else:
            return JsonResponse(
                {
                    "success": False,
                    "form_html": render_to_string(
                        "asset/timeseries_edit_form.html",
                        {"form": form},
                        request=request,
                    ),
                }
            )


@login_required
@require_http_methods(["POST"])
def timeseries_duplicate(request, ts_id):
    selected_timeseries = get_object_or_404(Timeseries, id=ts_id)

    if selected_timeseries.user != request.user:
        raise PermissionDenied

    if not selected_timeseries:
        messages.error(request, "No timeseries selected.")
        return HttpResponseRedirect(reverse("timeseries_dashboard"))

    selected_timeseries.pk = None
    selected_timeseries.name = f"{selected_timeseries.name} (Copy)"
    selected_timeseries.save()

    messages.success(request, "Timeseries successfully duplicated!")
    # load updated timeseries list

    context = timeseries_build_context(request, ts_id=selected_timeseries.id)
    table_html = render_to_string("asset/timeseries_table.html", context, request)
    details_html = render_to_string(
        "asset/timeseries_detail_panel.html", context, request
    )
    summary_html = render_to_string("asset/timeseries_summary.html", context, request)
    return HttpResponse(table_html + details_html + summary_html)


@login_required
@require_http_methods(["POST"])
def timeseries_delete(request, ts_id):
    timeseries = get_object_or_404(Timeseries, id=ts_id)

    if timeseries.user != request.user:
        raise PermissionDenied

    if request.method == "POST":
        timeseries.delete()
        messages.success(request, "Timeseries successfully deleted!")

    # load updated timeseries list
    timeseries_list = timeseries_sort_and_filter(request)

    context = {"timeseries_list": timeseries_list, "selected_timeseries": None}
    table_html = render_to_string("asset/timeseries_table.html", context, request)
    details_html = render_to_string(
        "asset/timeseries_detail_panel.html", context, request
    )
    summary_html = render_to_string("asset/timeseries_summary.html", context, request)
    return HttpResponse(table_html + details_html + summary_html)


@login_required
@require_http_methods(["POST"])
def timeseries_bulk_delete(request):
    selected = Timeseries.objects.filter(
        user=request.user, pk__in=request.POST.getlist("ids")
    )
    count = selected.count()
    selected.delete()
    if count:
        messages.success(request, f"{count} timeseries successfully deleted!")

    timeseries_list = timeseries_sort_and_filter(request)

    context = {"timeseries_list": timeseries_list, "selected_timeseries": None}
    table_html = render_to_string("asset/timeseries_table.html", context, request)
    summary_html = render_to_string("asset/timeseries_summary.html", context, request)
    details_html = render_to_string(
        "asset/timeseries_detail_panel.html", context, request
    )
    return HttpResponse(table_html + summary_html + details_html)


@require_http_methods(["GET"])
def not_implemented(request):
    """Function returns a message"""
    redirect_name = request.GET.get("url")
    excuses_design_under_development(request, link=True)

    return redirect(redirect_name)


@require_http_methods(["GET"])
def home(request):
    return render(request, "index.html")


@require_http_methods(["GET"])
def landing_commune(request):
    return render(request, "landing/commune.html")


@require_http_methods(["GET"])
def landing_cellular(request):
    return render(request, "landing/cellular.html")


@require_http_methods(["GET"])
def landing_default(request):
    return render(request, "landing/default.html")


@login_required
@require_http_methods(["POST"])
@user_is_owner
def scenario_upload(request, proj_id):
    # read the scenario file to a dict
    scenario_data = request.FILES["file"].read()
    scenario_data = json.loads(scenario_data)
    project = get_object_or_404(Project, id=proj_id)

    answer = HttpResponseRedirect(reverse("project_search"))
    file_format_error = False
    # make a single scenario within a list
    if isinstance(scenario_data, list) is False:
        if isinstance(scenario_data, dict) is True:
            if (
                "project" in scenario_data
                and "assets" in scenario_data
                and "busses" in scenario_data
            ):
                scenario_data = [scenario_data]
            else:
                file_format_error = True
                messages.error(
                    request,
                    _(
                        "The file you wanted to upload does not seem to be an exported scenario file. It might be an exported project file, in that case use the 'From file' option on the 'Create project' dropdown at the top of the projects view page."
                    ),
                )

    if file_format_error is False:
        new_scenario_name = request.POST.get("name")

        # load each of the scenario from the file into the database
        n_scenarios = len(scenario_data)
        for i, scen in enumerate(scenario_data):
            if new_scenario_name != "":
                if n_scenarios > 1:
                    scen["name"] = f"{new_scenario_name}_{i + 1}"
                else:
                    scen["name"] = new_scenario_name

            scen_id = load_scenario_from_dict(scen, user=request.user, project=project)
        answer = HttpResponseRedirect(
            reverse("project_search", args=[proj_id, scen_id])
        )

    return answer


# region Project


@login_required
@require_http_methods(["GET", "POST"])
def user_feedback(request):
    form = FeedbackForm(request.POST or None)
    if request.POST:
        if form.is_valid():
            feedback = form.save(commit=False)
            try:
                feedback.rating = [
                    key.split("-")[-1]
                    for key in request.POST.keys()
                    if key.startswith("rating")
                ][0]
            except:
                feedback.rating = None
            feedback.save()
            subject = f"[OpenPlan] Feedback for OpenPlan Tool  - {feedback.subject}"
            body = f"Feedback form for OpenPlan Tool  online api\n\nReceived Feedback\n-----------------\n\nTopic: {feedback.subject}\nContent: {feedback.feedback}\n\nInformation about sender\n------------------------\nName: {feedback.name}\n E-mail Address: {feedback.email}"
            try:
                send_feedback_email(subject, body)
                messages.success(request, "Thank you for your feedback.")
            except Exception as e:
                messages.success(request, e)
            return HttpResponseRedirect(reverse("project_search"))
    return render(request, "feedback.html", {"form": form})


@require_http_methods(["GET", "POST"])
def sponsor_feature(request):
    return render(request, "legal/sponsor_feature.html")


@login_required
@json_view
@require_http_methods(["GET"])
@user_is_owner
def project_members_list(request, proj_id):
    project = get_object_or_404(Project, pk=proj_id)

    viewers = project.viewers.values_list("email", flat=True)
    return JsonResponse(
        {"status": "success", "viewers": list(viewers)},
        status=201,
        content_type="application/json",
    )


@login_required
@require_http_methods(["POST"])
@user_is_owner
def project_share(request, proj_id):
    qs = request.POST
    project = get_object_or_404(Project, id=proj_id)

    form_item = ProjectShareForm(qs)

    if form_item.is_valid():
        success, message = project.add_viewer_if_not_exist(**form_item.cleaned_data)
        if success is True:
            messages.success(request, message)
        else:
            messages.error(request, message)

    return HttpResponseRedirect(reverse("project_search", args=[proj_id]))


@login_required
@json_view
@require_http_methods(["POST"])
@user_is_owner
def project_revoke_access(request, proj_id=None):
    qs = request.POST
    project = get_object_or_404(Project, id=proj_id)

    form_item = ProjectRevokeForm(qs, proj_id=proj_id)
    if form_item.is_valid():
        success, message = project.revoke_access(**form_item.cleaned_data)
        if success is True:
            messages.success(request, message)
        else:
            messages.error(request, message)

    return HttpResponseRedirect(reverse("project_search", args=[proj_id]))


@login_required
@json_view
@require_http_methods(["POST"])
@user_is_owner
def ajax_project_viewers_form(request):
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        proj_id = int(request.POST.get("proj_id"))
        form_item = ProjectRevokeForm(proj_id=proj_id)

        return render(
            request,
            "project/project_viewers_form.html",
            context={"form_item": form_item},
        )


@login_required
@require_http_methods(["GET"])
@user_has_read_rights
def project_detail(request, proj_id):
    project = get_object_or_404(Project, pk=proj_id)
    logger.info("Populating project and economic details in forms.")
    project_form = ProjectDetailForm(None, instance=project)
    economic_data_form = EconomicDataDetailForm(None, instance=project.economic_data)

    return render(
        request,
        "project/project_detail.html",
        {"project_form": project_form, "economic_data_form": economic_data_form},
    )


@login_required
@require_http_methods(["GET", "POST"])
def project_create(request):
    if request.POST:
        form = ProjectCreateForm(request.POST)
        if form.is_valid():
            logger.info("Creating new project with economic data.")
            economic_data = EconomicData.objects.create(
                duration=form.cleaned_data["duration"],
                currency=form.cleaned_data["currency"],
                discount=form.cleaned_data["discount"],
                tax=form.cleaned_data["tax"],
            )

            project = Project.objects.create(
                name=form.cleaned_data["name"],
                description=form.cleaned_data["description"],
                country=form.cleaned_data["country"],
                longitude=form.cleaned_data["longitude"],
                latitude=form.cleaned_data["latitude"],
                user=request.user,
                economic_data=economic_data,
            )
            return HttpResponseRedirect(reverse("project_search", args=[project.id]))
    else:
        form = ProjectCreateForm()
    return render(request, "project/project_create.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
@user_has_edit_rights
def project_update(request, proj_id):
    project = get_object_or_404(Project, id=proj_id)

    project_form = ProjectUpdateForm(request.POST or None, instance=project)
    economic_data_form = EconomicDataUpdateForm(
        request.POST or None, instance=project.economic_data
    )

    if request.method == "POST":
        qs_sim = Simulation.objects.filter(scenario__project=project)
        if qs_sim.exists():
            for form, object in (
                (project_form, project),
                (economic_data_form, project.economic_data),
            ):
                if form.has_changed():
                    for name in form.changed_data:
                        value = form.fields[name].clean(form.data[name])
                        # only update fields if they were changed
                        if getattr(object, name) != value:
                            # if simulation exists we keep track of the change
                            # if a previous change does not exist, we create one instance
                            # if it does exist, we update its value, or we discard the change
                            # if the assigned value is the same as the old one
                            for sim in qs_sim:
                                qs_param = ParameterChangeTracker.objects.filter(
                                    simulation=sim,
                                    name=name,
                                    parameter_category="project",
                                )
                                # if a previous change does not exist, we create one instance
                                if not qs_param.exists():
                                    pi = ParameterChangeTracker(
                                        simulation=sim,
                                        name=name,
                                        old_value=getattr(object, name),
                                        new_value=value,
                                        parameter_category="project",
                                    )
                                    pi.save()
                                # if it does exist, we update its value, or we discard the change
                                elif qs_param.count() == 1:
                                    pi = qs_param.get()
                                    old_value = pi.old_value
                                    if pi.parameter_type == "vector":
                                        old_value = (old_value, None)

                                    # if the assigned value is the same as the old one
                                    if value == form.fields[pi.name].clean(old_value):
                                        pi.delete()
                                    else:
                                        qs_param.update(new_value=value)

                                else:
                                    raise ValueError(
                                        "There are too many parameters which should be singled out"
                                    )

        if project_form.is_valid() and economic_data_form.is_valid():
            logger.info("Updating project with economic data...")

            project_form.save()
            economic_data_form.save()
            # Save was successful, so send message
            messages.success(request, _("Project Info updated successfully!"))
            return HttpResponseRedirect(reverse("project_search", args=[proj_id]))

    return render(
        request,
        "project/project_update.html",
        {
            "project_form": project_form,
            "economic_data_form": economic_data_form,
            "proj_id": proj_id,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
@user_is_owner
def project_export(request, proj_id):
    project = get_object_or_404(Project, id=proj_id)

    if request.method == "POST":
        bind_scenario_data = request.POST.get("bind_scenario_data", True)
        if bind_scenario_data == "True":
            bind_scenario_data = True
        if bind_scenario_data == "False":
            bind_scenario_data = False
    else:
        bind_scenario_data = True

    response = HttpResponse(
        json.dumps(project.export(bind_scenario_data=bind_scenario_data)),
        content_type="application/json",
    )
    response["Content-Disposition"] = f"attachment; filename=project{project.id}.json"
    return response


@login_required
@require_http_methods(["POST"])
def project_upload(request):
    # read the project file to a dict
    project_data = request.FILES["file"].read()
    project_data = json.loads(project_data)

    if isinstance(project_data, dict):
        new_project_name = request.POST.get("name")

        if new_project_name != "":
            project_data["name"] = new_project_name

        proj_id = load_project_from_dict(project_data, request.user)

        answer = HttpResponseRedirect(reverse("project_search", args=[proj_id]))

    else:
        messages.error(
            request,
            _(
                "The file you wanted to upload does not seem to be an exported project file. It might be an exported scenario file, in that case use the 'From file' option on the 'Create scenario' dropdown of a project in which you want to import your scenario."
            ),
        )
        answer = HttpResponseRedirect(reverse("project_search"))

    return answer


@login_required
@require_http_methods(["GET", "POST"])
def project_from_usecase(request, usecase_id=None):
    if request.method == "POST":
        usecase_id = request.POST.get("usecase", None)
    if usecase_id is not None:
        usecase_id = int(usecase_id)
    else:
        usecase_id = 0
    usecase = get_object_or_404(UseCase, id=usecase_id)
    proj_id = usecase.assign(request.user, locale_lang=request.LANGUAGE_CODE)

    return HttpResponseRedirect(reverse("project_search", args=[proj_id]))


@require_http_methods(["GET"])
def usecase_export(request, usecase_id):
    usecase = get_object_or_404(UseCase, id=usecase_id)

    response = HttpResponse(
        json.dumps(usecase.export(bind_scenario_data=True)),
        content_type="application/json",
    )
    response["Content-Disposition"] = f"attachment; filename=usecase_{usecase.id}.json"
    return response


@login_required
@require_http_methods(["POST"])
@user_has_read_rights
def project_delete(request, proj_id):
    project = get_object_or_404(Project, id=proj_id)

    if request.method == "POST":
        if request.user.is_owner(project):
            project.delete()
            messages.success(request, "Project successfully deleted!")
        else:
            viewer = project.viewers.filter(user=request.user)
            project.revoke_access(viewer)
            messages.success(request, "Project successfully removed from project list!")

    return HttpResponseRedirect(reverse("project_search"))


@login_required
@require_http_methods(["GET"])
def project_search(request, proj_id=None, scen_id=None):
    # project_list = Project.objects.filter(user=request.user)
    # shared_project_list = Project.objects.filter(viewers=request.user)
    combined_projects_list = (
        Project.objects.filter(
            Q(user=request.user) | Q(viewers__user__email=request.user.email)
        )
        .distinct()
        .order_by("date_created")
        .reverse()
    )

    scenario_upload_form = UploadFileForm(
        labels=dict(name=_("New scenario name"), file=_("Scenario file"))
    )
    project_upload_form = UploadFileForm(
        labels=dict(name=_("New project name"), file=_("Project file"))
    )
    project_share_form = ProjectShareForm()
    project_revoke_form = ProjectRevokeForm(proj_id=proj_id)
    usecase_form = UseCaseForm(
        usecase_qs=UseCase.objects.all(), usecase_url=reverse("usecase_search")
    )

    msg = "<center>Dear OpenPlan user,<br> On the 2nd of November, we updated the database to replace the current simulation backend.<br>The operation went successful and we adapted the frontend on November 11th<br></center>"
    # messages.warning(request, mark_safe(msg))

    return render(
        request,
        "project/project_search.html",
        {
            "project_list": combined_projects_list,
            "proj_id": proj_id,
            "scen_id": scen_id,
            "scenario_upload_form": scenario_upload_form,
            "project_upload_form": project_upload_form,
            "project_share_form": project_share_form,
            "project_revoke_form": project_revoke_form,
            "usecase_form": usecase_form,
            "translated_text": {
                "showScenarioText": _("Show scenarios"),
                "hideScenarioText": _("Hide scenarios"),
            },
            "warning_boxes": {
                "project_delete": _("Are you sure you want to delete this project?")
                + "\n"
                + _("This will also delete all related project data")
                + ".",
                "scenario_delete": _("Are you sure you want to delete this scenario?")
                + "\n"
                + _("This action cannot be undone")
                + ".",
            },
        },
    )


@login_required
@require_http_methods(["POST"])
@user_has_edit_rights
def project_duplicate(request, proj_id):
    """Duplicates the selected project along with its associated scenarios"""
    project = get_object_or_404(Project, pk=proj_id)

    # duplicate the project
    dm = project.export(bind_scenario_data=True)
    new_proj_id = load_project_from_dict(dm, user=request.user)
    return HttpResponseRedirect(reverse("project_search", args=[new_proj_id]))


@login_required
@require_http_methods(["GET"])
@user_has_read_rights
def project_asset_info(request, proj_id):
    project = get_object_or_404(Project, pk=proj_id)

    result = {
        "project_id": project.id,
        "project_name": project.name,
        "assets": [],
    }

    scenarios = Scenario.objects.filter(project=project).order_by("id")

    assets_info = []

    for scenario in scenarios:
        assets = (
            Asset.objects.filter(
                scenario=scenario,
                parent_asset__isnull=True,
            )
            .select_related("asset_type")
            .order_by("id")
        )

        for asset in assets:
            assets_info.append(
                {
                    "name": asset.name,
                    "asset_type": asset.asset_type.asset_type,
                    "uuid": str(asset.unique_id),
                    "scenario_id": scenario.id,
                }
            )

    result["assets"] = assets_info

    return JsonResponse(result)


# endregion Project


# region Usecase
@require_http_methods(["GET"])
def usecase_search(request, usecase_id=None, scen_id=None):
    usecase_list = UseCase.objects.filter(id__gt=3000)

    return render(
        request,
        "usecase/usecase_search.html",
        {
            "usecase_list": usecase_list,
            "usecase_id": usecase_id,
            "scen_id": scen_id,
            "translated_text": {
                "showScenarioText": _("Show scenarios"),
                "hideScenarioText": _("Hide scenarios"),
            },
        },
    )


@require_http_methods(["GET"])
def usecase_asset_info(request, proj_id):
    project = get_object_or_404(UseCase, pk=proj_id)

    result = {
        "project_id": project.id,
        "project_name": project.name,
        "assets": [],
    }

    scenarios = Scenario.objects.filter(project=project).order_by("id")

    assets_info = []

    for scenario in scenarios:
        assets = (
            Asset.objects.filter(
                scenario=scenario,
                parent_asset__isnull=True,
            )
            .select_related("asset_type")
            .order_by("id")
        )

        for asset in assets:
            assets_info.append(
                {
                    "name": asset.name,
                    "asset_type": asset.asset_type.asset_type,
                    "uuid": str(asset.unique_id),
                    "scenario_id": scenario.id,
                }
            )

    result["assets"] = assets_info

    return JsonResponse(result)


@json_view
@require_http_methods(["GET"])
def usecase_scenarios_info(request):
    data = {}

    usecases = UseCase.objects.all().order_by("id")

    for usecase in usecases:
        for scenario in usecase.scenario_set.all().order_by("name"):
            data[scenario.name] = {
                "scenario_id": scenario.id,
                "project_id": usecase.id,
            }

    return JsonResponse(data)


# endregion Usecase

# region Comment


@login_required
@require_http_methods(["GET", "POST"])
def comment_create(request, proj_id):
    project = get_object_or_404(Project, pk=proj_id)

    if request.POST:
        form = CommentForm(request.POST)
        if form.is_valid():
            Comment.objects.create(
                name=form.cleaned_data["name"],
                body=form.cleaned_data["body"],
                project=project,
            )
            return HttpResponseRedirect(reverse("scenario_search", args=[proj_id, 1]))

    else:  # GET
        form = CommentForm()

    return render(request, "comment/comment_create.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def comment_update(request, com_id):
    comment = get_object_or_404(Comment, pk=com_id)

    if comment.project.user != request.user:
        raise PermissionDenied

    if request.POST:
        form = CommentForm(request.POST)
        if form.is_valid():
            comment.name = form.cleaned_data["name"]
            comment.body = form.cleaned_data["body"]
            comment.save()
            return HttpResponseRedirect(
                reverse("scenario_search", args=[comment.project.id, 1])
            )
    else:  # GET
        form = CommentForm(instance=comment)

    return render(request, "comment/comment_update.html", {"form": form})


@login_required
@require_http_methods(["POST"])
def comment_delete(request, com_id):
    comment = get_object_or_404(Comment, pk=com_id)

    if comment.project.user != request.user:
        raise PermissionDenied

    if request.POST:
        comment.delete()
        messages.success(request, "Comment successfully deleted!")
        return HttpResponseRedirect(
            reverse("scenario_search", args=[comment.project.id, 1])
        )


# endregion Comment


# region Scenario


@login_required
@require_http_methods(["GET"])
def scenario_search(request, proj_id, show_comments=0):
    """
    This view renders the scenarios and comments search html template.

    args: proj_id, show_comments
    proj_id: The Project id the user requests to observe associated scenarios and comments.
    show_comments: An integer flag to indicate wether the page will open on scenarios tab or comments tab.
    If show_comments==1 the html page will load and following a click event will change the active tab to comments.
    Otherwise the default scenarios tab will be presented to the user.

    Returns: A rendered html template.
    """
    project = get_object_or_404(Project, pk=proj_id)
    return render(
        request,
        "scenario/scenario_search.html",
        {
            "comment_list": project.comment_set.all(),
            "scenarios_list": project.scenario_set.all(),
            "project": project,
            "show_comments": show_comments,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def scenario_select_project(request, step_id=0, max_step=1):
    user_projects = fetch_user_projects(request.user)
    if request.method == "GET":
        if user_projects.exists():
            form = ScenarioSelectProjectForm(project_queryset=user_projects)
            answer = render(
                request,
                f"scenario/{SCENARIOS_STEPS[step_id]}.html",
                {
                    "form": form,
                    "step_id": step_id,
                    "step_list": [_("Project selection")] + STEP_LIST,
                    "max_step": max_step,
                },
            )
        else:
            messages.info(
                request, _("You have currently no projects, please create one first")
            )
            answer = HttpResponseRedirect(reverse("project_search"))

    elif request.method == "POST":
        form = ScenarioSelectProjectForm(request.POST, project_queryset=user_projects)

        if form.is_valid():
            proj_id = form.cleaned_data.get("project").id
            answer = HttpResponseRedirect(
                reverse("scenario_create_parameters", args=[proj_id])
            )

    return answer


@login_required
@require_http_methods(["GET", "POST"])
@user_has_read_rights
def scenario_create_parameters(request, proj_id, scen_id=None, step_id=1, max_step=2):
    project = get_object_or_404(Project, pk=proj_id)
    # all projects which the user is able to select (the one the user created)
    user_projects = fetch_user_projects(request.user)

    form = ScenarioCreateForm(
        initial={"project": project}, project_queryset=user_projects
    )
    if scen_id == "None":
        scen_id = None

    if request.method == "GET":
        if scen_id is not None:
            scenario = get_object_or_404(Scenario, id=scen_id)
            form = ScenarioUpdateForm(
                None, instance=scenario, project_queryset=user_projects
            )

            # if a simulation object linked to this scenario exists, all steps have been already fullfilled
            qs_sim = Simulation.objects.filter(scenario=scenario)
            if qs_sim.exists():
                max_step = MAX_STEP
                existing_simulation = True
            else:
                existing_simulation = False
                # if a connexion object linked to this scenario exists, topology has already been saved once
                qs_topo = ConnectionLink.objects.filter(scenario_id=scen_id)
                if qs_topo.exists():
                    max_step = 3
        else:
            scenario = None
            existing_simulation = False
        answer = render(
            request,
            f"scenario/{SCENARIOS_STEPS[step_id]}.html",
            {
                "form": form,
                "proj_id": proj_id,
                "proj_name": project.name,
                "scenario": scenario,
                "existing_simulation": existing_simulation,
                "scen_id": scen_id,
                "step_id": step_id,
                "step_list": STEP_LIST,
                "max_step": max_step,
            },
        )

    elif request.method == "POST":
        form = ScenarioCreateForm(request.POST, project_queryset=user_projects)

        if form.is_valid():
            if scen_id is None:
                scenario = Scenario()
            else:
                scenario = Scenario.objects.get(id=scen_id)

            # Only allow edition in DB for owner or share with edit rights
            selected_project = form.cleaned_data["project"]
            if request.user.has_edit_rights(selected_project):
                qs_sim = Simulation.objects.filter(scenario__id=scenario.id)
                # update the parameter values which are different from existing values
                for name, value in form.cleaned_data.items():
                    # only update fields if they were changed
                    if getattr(scenario, name) != value:
                        # if simulation exists we keep track of the change
                        if qs_sim.exists():
                            # if a previous change does not exist, we create one instance
                            # if it does exist, we update its value, or we discard the change
                            # if the assigned value is the same as the old one
                            qs_param = ParameterChangeTracker.objects.filter(
                                simulation=qs_sim.get(),
                                name=name,
                                parameter_category="scenario",
                            )
                            # if a previous change does not exist, we create one instance
                            if not qs_param.exists():
                                pi = ParameterChangeTracker(
                                    simulation=scenario.simulation,
                                    name=name,
                                    old_value=getattr(scenario, name),
                                    new_value=value,
                                    parameter_category="scenario",
                                )
                                pi.save()
                            # if it does exist, we update its value, or we discard the change
                            elif qs_param.count() == 1:
                                pi = qs_param.get()
                                old_value = pi.old_value
                                if pi.parameter_type == "vector":
                                    old_value = (old_value, None)

                                # if the assigned value is the same as the old one
                                if value == form.fields[pi.name].clean(old_value):
                                    pi.delete()
                                else:
                                    qs_param.update(new_value=value)

                            else:
                                raise ValueError(
                                    "There are too many parameters which should be singled out"
                                )
                        setattr(scenario, name, value)

                # update the project associated to the scenario
                proj_id = scenario.project.id
                scenario.save()
            answer = HttpResponseRedirect(
                reverse("scenario_create_topology", args=[proj_id, scenario.id])
            )

    return answer


@login_required
@require_http_methods(["GET", "POST"])
def scenario_create_topology(request, proj_id, scen_id, step_id=2, max_step=3):
    components = {
        "providers": {
            "dso": ASSET_VERBOSE_NAMES["dso"],
            "gas_dso": ASSET_VERBOSE_NAMES["gas_dso"],
            "h2_dso": ASSET_VERBOSE_NAMES["h2_dso"],
            "heat_dso": ASSET_VERBOSE_NAMES["heat_dso"],
        },
        "production": {
            "pv_plant": ASSET_VERBOSE_NAMES["pv_plant"],
            "wind_plant": ASSET_VERBOSE_NAMES["wind_plant"],
            "biogas_plant": ASSET_VERBOSE_NAMES["biogas_plant"],
            "geothermal_conversion": ASSET_VERBOSE_NAMES["geothermal_conversion"],
            "solar_thermal_plant": ASSET_VERBOSE_NAMES["solar_thermal_plant"],
            # "commodity": ASSET_VERBOSE_NAMES["commodity"],
            # "shortage": ASSET_VERBOSE_NAMES["shortage"],
        },
        "conversion": {
            "electrical_transformer": ASSET_VERBOSE_NAMES["electrical_transformer"],
            "diesel_generator": ASSET_VERBOSE_NAMES["diesel_generator"],
            "fuel_cell": ASSET_VERBOSE_NAMES["fuel_cell"],
            "gas_boiler": ASSET_VERBOSE_NAMES["gas_boiler"],
            "electrolyzer": ASSET_VERBOSE_NAMES["electrolyzer"],
            "heat_pump": ASSET_VERBOSE_NAMES["heat_pump"],
            "chp": ASSET_VERBOSE_NAMES["chp"],
            "chp_fixed_ratio": ASSET_VERBOSE_NAMES["chp_fixed_ratio"],
            # "auxiliary_heat": ASSET_VERBOSE_NAMES["auxiliary_heat"],
        },
        "storage": {
            "bess": ASSET_VERBOSE_NAMES["bess"],
            # "gess": ASSET_VERBOSE_NAMES["gess"],
            "h2ess": ASSET_VERBOSE_NAMES["h2ess"],
            "hess": ASSET_VERBOSE_NAMES["hess"],
        },
        "demand": {
            "demand": ASSET_VERBOSE_NAMES["demand"],
            # "gas_demand": ASSET_VERBOSE_NAMES["gas_demand"],
            "h2_demand": ASSET_VERBOSE_NAMES["h2_demand"],
            "heat_demand": ASSET_VERBOSE_NAMES["heat_demand"],
            # "sink": ASSET_VERBOSE_NAMES["sink"],
            # "excess": ASSET_VERBOSE_NAMES["excess"],
        },
        "transport": {
            "heating_network": ASSET_VERBOSE_NAMES["heating_network"],
            "heating_pipe": ASSET_VERBOSE_NAMES["heating_pipe"],
        },
        "bus": {
            "bus-electricity": ASSET_VERBOSE_NAMES["bus-electricity"],
            "bus-heat": ASSET_VERBOSE_NAMES["bus-heat"],
            "bus-gas": ASSET_VERBOSE_NAMES["bus-gas"],
            "bus-h2": ASSET_VERBOSE_NAMES["bus-h2"],
        },
    }
    group_names = {group: _(group) for group in components}

    # TODO: if the scenario exists, load it, otherwise default form

    scenario = get_object_or_404(Scenario, pk=scen_id)
    project = get_object_or_404(Project, pk=proj_id)

    if request.user.has_edit_rights(project):
        user_has_right_to_save = True
        # raise PermissionDenied
    else:
        user_has_right_to_save = False

    if request.method == "POST":
        # called by function save_topology() in templates/scenario/scenario_create_topology.html

        if user_has_right_to_save is False:
            return JsonResponse({"success": True}, status=403)

        topologies = json.loads(request.body)
        node_list = [NodeObject(topology) for topology in topologies]

        # delete objects from database which were deleted by the user
        update_deleted_objects_from_database(scen_id, node_list)

        for node_obj in node_list:
            node_obj.update_connection_links(scen_id)
        return JsonResponse({"success": True}, status=200)
    else:
        scenario = get_object_or_404(Scenario, pk=scen_id)

        # if a simulation object linked to this scenario exists, all steps have been already fullfilled
        qs_sim = Simulation.objects.filter(scenario=scenario)
        if qs_sim.exists():
            max_step = MAX_STEP
            existing_simulation = True
        else:
            existing_simulation = False

        # this is a dict with keys "busses", "assets" and "links"
        topology_data_list = load_scenario_topology_from_db(scen_id)
        return render(
            request,
            f"scenario/{SCENARIOS_STEPS[step_id]}.html",
            {
                "scenario": scenario,
                "existing_simulation": existing_simulation,
                "scen_id": scen_id,
                "proj_id": scenario.project.id,
                "proj_name": scenario.project.name,
                "topology_data_list": json.dumps(topology_data_list),
                "user_has_right_to_save": user_has_right_to_save,
                "step_id": step_id,
                "step_list": STEP_LIST,
                "max_step": max_step,
                "components": components,
                "group_names": group_names,
            },
        )


@login_required
@require_http_methods(["GET", "POST"])
@user_has_read_rights
def scenario_create_constraints(request, proj_id, scen_id, step_id=3, max_step=4):
    constraints_labels = {
        "minimal_degree_of_autonomy": _("Minimal degree of autonomy"),
        "minimal_renewable_factor": _("Minimal share of renewables"),
        "maximum_emissions": _("Maximal CO2 emissions"),
        "net_zero_energy": _("Net zero energy system"),
    }
    constraints_forms = {
        "minimal_degree_of_autonomy": MinDOAConstraintForm,
        "minimal_renewable_factor": MinRenewableConstraintForm,
        # "maximum_emissions": MaxEmissionConstraintForm,
        # "net_zero_energy": NZEConstraintForm,
    }

    constraints_models = {
        "minimal_degree_of_autonomy": MinDOAConstraint,
        "minimal_renewable_factor": MinRenewableConstraint,
        "maximum_emissions": MaxEmissionConstraint,
        "net_zero_energy": NZEConstraint,
    }

    scenario = get_object_or_404(Scenario, pk=scen_id)
    project = get_object_or_404(Project, pk=proj_id)

    if request.user.has_edit_rights(project):
        user_has_right_to_save = True
    else:
        user_has_right_to_save = False

    qs_sim = Simulation.objects.filter(scenario=scenario)

    if request.method == "GET":
        # if a simulation object linked to this scenario exists, all steps have been already fullfilled
        if qs_sim.exists():
            max_step = 5
            existing_simulation = True
        else:
            existing_simulation = False

        # prepare the forms for each constraint
        unbound_forms = {}
        for constraint_type, constraint_form in constraints_forms.items():
            # check whether the constraint is already associated to the scenario
            qs = constraints_models[constraint_type].objects.filter(scenario=scenario)
            if qs.exists():
                unbound_forms[constraint_type] = constraint_form(
                    prefix=constraint_type, instance=qs[0]
                )
            else:
                unbound_forms[constraint_type] = constraint_form(prefix=constraint_type)
            unbound_forms[constraint_type].fields["help_text"].help_text = _(
                PARAMETERS[constraint_type][":Definition_Long:"]
            )

        return render(
            request,
            f"scenario/{SCENARIOS_STEPS[step_id]}.html",
            {
                "scenario": scenario,
                "existing_simulation": existing_simulation,
                "scen_id": scen_id,
                "proj_id": scenario.project.id,
                "proj_name": scenario.project.name,
                "user_has_right_to_save": user_has_right_to_save,
                "step_id": step_id,
                "step_list": STEP_LIST,
                "max_step": max_step,
                "forms": unbound_forms,
                "forms_labels": constraints_labels,
            },
        )
    elif request.method == "POST":
        if user_has_right_to_save is True:
            for constraint_type, form_model in constraints_forms.items():
                form = form_model(request.POST, prefix=constraint_type)

                if form.is_valid():
                    # check whether the constraint is already associated to the scenario
                    qs = constraints_models[constraint_type].objects.filter(
                        scenario=scenario
                    )
                    if qs.exists():
                        if len(qs) == 1:
                            constraint_instance = qs[0]
                            for name, value in form.cleaned_data.items():
                                if name != "help_text":
                                    if getattr(constraint_instance, name) != value:
                                        setattr(constraint_instance, name, value)
                                        if qs_sim.exists():
                                            qs_sim.update(status=MODIFIED)

                    else:
                        constraint_instance = form.save(commit=False)
                        constraint_instance.scenario = scenario

                    if constraint_type == "net_zero_energy":
                        constraint_instance.value = constraint_instance.activated

                    if request.user.has_edit_rights(scenario.project):
                        constraint_instance.save()

        return HttpResponseRedirect(reverse("scenario_review", args=[proj_id, scen_id]))


@login_required
@require_http_methods(["GET", "POST"])
@user_has_read_rights
def scenario_review(request, proj_id, scen_id, step_id=3, max_step=MAX_STEP):
    scenario = get_object_or_404(Scenario, pk=scen_id)

    if request.method == "GET":
        html_template = "scenario/simulation/no-status.html"
        context = {
            "scenario": scenario,
            "scen_id": scen_id,
            "proj_id": scenario.project.id,
            "proj_name": scenario.project.name,
            "step_id": step_id,
            "step_list": STEP_LIST,
            "max_step": max_step,
            "MVS_GET_URL": MVS_GET_URL,
            "EZP_GET_URL": EZP_GET_URL,
            "MVS_LP_FILE_URL": MVS_LP_FILE_URL,
        }

        if SHOW_MVS is True:
            context.update({"show_mvs_button": True})

        qs = Simulation.objects.filter(scenario_id=scen_id)

        dp_results_error = has_invalid_dp_results(scen_id)

        if qs.exists():
            simulation = qs.first()

            if simulation.status == PENDING:
                if simulation.server == "MVS":
                    fetch_mvs_simulation_results(simulation)
                else:
                    fetch_ezp_simulation_results(simulation)

            context.update(
                {
                    "sim_id": simulation.id,
                    "simulation_status": simulation.status,
                    "secondsElapsed": simulation.elapsed_seconds,
                    "rating": simulation.user_rating,
                    "sim_server": simulation.server,
                    "mvs_token": simulation.mvs_token,
                    "mvs_version": (simulation.mvs_version or "undefined"),
                }
            )
            if simulation.status == DONE:
                html_template = "scenario/simulation/success.html"
                msg = None
                if dp_results_error == "reset":
                    msg = _(
                        "The simulation was performed with an outdated simulation server version, please reset it and start a new one"
                    )
                # Look for back compatibility of simulation results with the result view
                qs = FancyResults.objects.filter(simulation=simulation)
                if not qs.exists():
                    # If no updated results exist, try to generate them from simulation results
                    # TODO look for parse_mvs_results and replace with parse_ezp_results
                    if simulation.server == "MVS":
                        parse_mvs_results(simulation, simulation.results)
                    else:
                        parse_ezp_results(simulation, simulation.results)

                    qs = FancyResults.objects.filter(simulation=simulation)
                    # inform the user about the problem if the updated results could not be parsed from the existing simulation
                    if not qs.exists():
                        if dp_results_error == "reparse":
                            msg = _(
                                "The simulation was performed with an outdated simulation server version, please reset it rerun the simulation"
                            )

                        simulation.status = ERROR
                        simulation.errors = _(
                            "The simulation was performed with an older simulation version which is not compatible with the result view anymore, please reset and rerun the simulation"
                        )
                elif dp_results_error == "reparse":
                    msg = _(
                        "The simulation was performed with an outdated simulation server version, please reset it rerun the simulation"
                    )

                if msg is not None:
                    messages.warning(request, msg)
            if simulation.status == ERROR:
                context.update({"simulation_error_msg": simulation.errors})
                html_template = "scenario/simulation/error.html"
            elif simulation.status == PENDING:
                html_template = "scenario/simulation/pending.html"

            qs_param = ParameterChangeTracker.objects.filter(
                simulation=scenario.simulation
            )
            qs_asset = AssetChangeTracker.objects.filter(simulation=scenario.simulation)
            if qs_param.exists() or qs_asset.exists():
                context.update(
                    {
                        "project_parameters": [
                            p for p in qs_param.filter(parameter_category="project")
                        ],
                        "scenario_parameters": [
                            p for p in qs_param.filter(parameter_category="scenario")
                        ],
                        "asset_parameters": [
                            p for p in qs_param.filter(parameter_category="asset")
                        ],
                        "asset_create": [p for p in qs_asset.filter(action=1)],
                        "asset_delete": [p for p in qs_asset.filter(action=0)],
                    }
                )

                html_template = "scenario/simulation/modified.html"
        else:
            print("no simulation existing")

        return render(request, html_template, context)


@login_required
@require_http_methods(["GET"])
def back_to_scenario_review(request, proj_id):
    selected_scenario = get_selected_scenarios_in_cache(request, proj_id)

    if len(selected_scenario) >= 1:
        scen_id = selected_scenario[0]
        answer = scenario_review(request, proj_id, scen_id)
    else:
        messages.error(
            request,
            _(
                "No scenario was available in the cache, try refreshing the page and make sure one scenario is selected."
            ),
        )
        answer = HttpResponseRedirect(request.headers.get("Referer"))

    return answer


SCENARIOS_STEPS = {
    1: "scenario_create_parameters",
    2: "scenario_create_topology",
    # 3: "scenario_create_constraints",
    3: "scenario_review",
    4: "scenario_visualize_results",
}


@login_required
@require_http_methods(["GET"])
def scenario_steps(request, proj_id, step_id=None, scen_id=None):
    if step_id is None:
        return HttpResponseRedirect(reverse("scenario_steps", args=[proj_id, 1]))

    return HttpResponseRedirect(
        reverse(SCENARIOS_STEPS[step_id], args=[proj_id, scen_id])
    )


# TODO delete this useless code here
@login_required
@require_http_methods(["GET"])
@user_has_read_rights
def scenario_view(request, scen_id, step_id):
    """Scenario View. GET request only."""
    scenario = get_object_or_404(Scenario, pk=scen_id)
    return HttpResponseRedirect(reverse("project_search", args=[scenario.project.id]))


# TODO delete this useless code here
@login_required
@require_http_methods(["GET"])
@user_is_owner
def scenario_update(request, scen_id, step_id):
    """Scenario Update View. POST request only."""
    scenario = get_object_or_404(Scenario, pk=scen_id)
    if request.POST:
        form = ScenarioUpdateForm(request.POST)
        if form.is_valid():
            [
                setattr(scenario, name, value)
                for name, value in form.cleaned_data.items()
            ]
            scenario.save(update_fields=form.cleaned_data.keys())
            return HttpResponseRedirect(
                reverse("project_search", args=[scenario.project.id])
            )
    else:
        raise Http404("An error occurred while updating the Scenario.")


@login_required
@require_http_methods(["GET"])
@user_has_edit_rights
def scenario_duplicate(request, scen_id):
    """duplicates the selected scenario and all of its associated components (topology data included)"""
    scenario = get_object_or_404(Scenario, pk=scen_id)
    project = scenario.project
    dm = scenario.export()
    load_scenario_from_dict(dm, user=request.user, project=project)
    return HttpResponseRedirect(reverse("project_search", args=[project.id]))


@login_required
@require_http_methods(["POST"])
def scenario_export(request, proj_id):
    response = HttpResponseRedirect(reverse("project_search", args=[proj_id]))

    # get the selected scenarios under the project view and export them into a file
    scenario_ids = request.POST.get("scenario_ids")
    if scenario_ids is not None:
        scenario_ids = json.loads(scenario_ids)
        scenario_data = []
        for scen_id in scenario_ids:
            scenario = get_object_or_404(Scenario, id=int(scen_id))
            scenario_data.append(scenario.export(bind_project_data=True))
        response = HttpResponse(
            json.dumps(scenario_data), content_type="application/json"
        )
        response["Content-Disposition"] = "attachment; filename=scenario.json"
    return response


@login_required
@require_http_methods(["GET"])
@user_is_owner
def scenario_export_as_datapackage(request, scen_id, n_timestamps=None):
    scenario = get_object_or_404(Scenario, id=int(scen_id))

    with tempfile.TemporaryDirectory() as temp_dir:
        destination_path = Path(temp_dir)
        # write the content of the scenario into a temp directory
        scenario_folder = scenario.to_datapackage(
            destination_path, n_timestamps=n_timestamps
        )

        # Place the temp directory into a zip folder
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as zip_file:
            for file_path in destination_path.rglob("*"):  # Recursively walk all files
                if file_path.is_file():
                    # Relative path inside ZIP
                    arcname = file_path.relative_to(destination_path)
                    with open(file_path, "rb") as f:
                        zip_file.writestr(str(arcname), f.read())

        # Let the user download the zip file
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = (
            f'attachment; filename="datapackage_scenario_{scen_id}.zip"'
        )

    return response


@login_required
@require_http_methods(["GET"])
@user_is_owner
def scenario_export_as_jsonified_datapackage(request, scen_id, n_timestamps=None):
    scenario = get_object_or_404(Scenario, id=int(scen_id))

    json_dp = scenario.to_jsonified_datapackage(n_timestamps=n_timestamps)
    response = JsonResponse(json_dp, status=200, content_type="application/json")

    return response


@login_required
@require_http_methods(["GET"])
def reparse_scenario_simulation_results(request, scen_id):
    scenario = get_object_or_404(Scenario, id=scen_id)
    simulation = scenario.simulation
    if simulation is not None:
        dp_results_error = has_invalid_dp_results(scen_id)
        if dp_results_error == "reparse":
            simulation.dp_results = json.loads(simulation.dp_results)
            if isinstance(simulation.graphs, str):
                simulation.graphs = json.loads(simulation.graphs)
            if isinstance(simulation.tables, str):
                simulation.tables = json.loads(simulation.tables)
            simulation.save()
            messages.info(
                request,
                _(
                    "The JSONFields of the simulation are now not jsonified strings anymore, maybe it fixed your results view"
                ),
            )
        else:
            answer = fetch_ezp_simulation_results(simulation, force_fetch=True)
            if isinstance(answer, bool) and simulation.status == DONE:
                parse_ezp_results(simulation, simulation.results)
                messages.info(request, _("The reparsing was successful"))
            else:
                messages.error(
                    request, _("The reparsing could not happend due to : ") + answer
                )
    else:
        messages.warning(
            request,
            _(
                "The scenario you provided for reparsing doesn't have a simulation, please start a simulation first"
            ),
        )
    return HttpResponseRedirect(
        reverse(
            "scenario_review",
            args=[scenario.project.id, scenario.id],
        )
    )


@login_required
@require_http_methods(["GET"])
@user_is_owner
def project_export_as_datapackage(request, proj_id, n_timestamps=None):
    project = get_object_or_404(Project, id=int(proj_id))

    with tempfile.TemporaryDirectory() as temp_dir:
        destination_path = Path(temp_dir)

        for scenario in project.scenario_set.all():
            scenario.to_datapackage(destination_path, n_timestamps=n_timestamps)

        # Place the temp directory into a zip folder
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as zip_file:
            for file_path in destination_path.rglob("*"):  # Recursively walk all files
                if file_path.is_file():
                    # Relative path inside ZIP
                    arcname = file_path.relative_to(destination_path)
                    with open(file_path, "rb") as f:
                        zip_file.writestr(str(arcname), f.read())

        # Let the user download the zip file
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = (
            f'attachment; filename="datapackage_project_{proj_id}.zip"'
        )

    return response


@login_required
@require_http_methods(["POST"])
@user_is_owner
def scenario_delete(request, scen_id):
    scenario = get_object_or_404(Scenario, id=scen_id)
    if request.POST:
        scenario.delete()
        messages.success(request, "scenario successfully deleted!")
        return HttpResponseRedirect(
            reverse("project_search", args=[scenario.project.id])
        )


@login_required
@require_http_methods(["POST"])
@user_is_owner
def scenario_reset_simulation(request, scen_id):
    scenario = get_object_or_404(Scenario, id=scen_id)
    if request.POST:
        scenario.simulation.delete()
        messages.success(request, "simulation successfully reset!")
        return HttpResponseRedirect(
            reverse("project_search", args=[scenario.project.id])
        )


# endregion Scenario

# start region ParameterChangeTracker


@login_required
@require_http_methods(["POST"])
@user_has_edit_rights
def reset_scenario_changes(request, scen_id):
    scenario = get_object_or_404(Scenario, id=scen_id)

    if request.POST:
        qs = ParameterChangeTracker.objects.filter(simulation=scenario.simulation)
        # TODO reverse the changes here
        qs.delete()
        if len(qs) == 0:
            messages.success(request, _("Scenario changes successfully reversed!"))
        return HttpResponseRedirect(
            reverse("scenario_review", args=[scenario.project.id, scen_id])
        )


# end region ParameterChangeTracker


@login_required
@require_http_methods(["GET", "POST"])
@user_is_owner
def sensitivity_analysis_create(request, scen_id, sa_id=None, step_id=4):
    excuses_design_under_development(request)
    scenario = get_object_or_404(Scenario, id=scen_id)

    if request.method == "GET":
        if sa_id is not None:
            sa_item = get_object_or_404(SensitivityAnalysis, id=sa_id)
            sa_form = SensitivityAnalysisForm(scen_id=scen_id, instance=sa_item)
            sa_status = sa_item.status
            mvs_token = sa_item.mvs_token
        else:
            number_existing_sa = scenario.sensitivityanalysis_set.all().count()
            sa_item = None
            sa_status = None
            mvs_token = None
            sa_form = SensitivityAnalysisForm(
                scen_id=scen_id,
                initial={"name": f"sensitivity_analysis_{number_existing_sa + 1}"},
            )

        answer = render(
            request,
            "scenario/sensitivity_analysis.html",
            {
                "proj_id": scenario.project.id,
                "proj_name": scenario.project.name,
                "scenario": scenario,
                "scen_id": scen_id,
                "step_id": step_id,
                "step_list": STEP_LIST + [_("Sensitivity analysis")],
                "max_step": 5,
                "MVS_SA_GET_URL": MVS_SA_GET_URL,
                "sa_form": sa_form,
                "sa_status": sa_status,
                "sa_id": sa_id,
                "mvs_token": mvs_token,
            },
        )

    if request.method == "POST":
        qs = request.POST
        sa_form = SensitivityAnalysisForm(qs)

        if sa_form.is_valid():
            sa_item = sa_form.save(commit=False)
            # TODO if the reference value is not the same as in the current scenario, duplicate the scenario and bind the duplicate to sa_item
            # TODO check if the scenario is already bound to a SA
            sa_item.set_reference_scenario(scenario)
            try:
                data_clean = format_scenario_for_mvs(scenario)
            except Exception as e:
                error_msg = f"Scenario Serialization ERROR! User: {scenario.project.user.username}. Scenario Id: {scenario.id}. Thrown Exception: {e}."
                logger.error(error_msg)
                messages.error(request, error_msg)
                answer = JsonResponse(
                    {"error": f"Scenario Serialization ERROR! Thrown Exception: {e}."},
                    status=500,
                    content_type="application/json",
                )

            sa_item.save()

            # Add the information about the sensitivity analysis to the json
            data_clean.update(sa_item.payload)
            # Make simulation request to MVS
            response = mvs_sensitivity_analysis_request(data_clean)

        if response is None:
            error_msg = "Could not communicate with the simulation server."
            logger.error(error_msg)
            messages.error(request, error_msg)
            # TODO redirect to prefilled feedback form / bug form
            answer = JsonResponse(
                {"status": "error", "error": error_msg},
                status=407,
                content_type="application/json",
            )
        else:
            sa_item.mvs_token = response["id"] if response["id"] else None
            # import pdb; pdb.set_trace()
            # sa_item.parse_server_response(response)

            if "status" in response.keys() and (
                response["status"] == DONE or response["status"] == ERROR
            ):
                # TODO call method to fetch response here
                sa_item.status = response["status"]
                sa_item.response = response["results"]
                # Simulation.objects.filter(scenario_id=scen_id).delete()
                # TODO the reference scenario should have its simulation replaced by this one if successful, this can be done via the mvs_token of the simulation

                sa_item.end_date = datetime.datetime.now()
            else:  # PENDING
                sa_item.status = response["status"]
                # create a task which will update simulation status
                # TODO check it does the right thing with sensitivity analysis

            sa_item.elapsed_seconds = (
                datetime.datetime.now() - sa_item.start_date
            ).seconds
            sa_item.save()
            answer = HttpResponseRedirect(
                reverse("sensitivity_analysis_review", args=[scen_id, sa_item.id])
            )

    return answer


# region timeseries


@json_view
@login_required
@require_http_methods(["GET", "POST"])
def upload_timeseries(request):
    if request.method == "GET":
        n = Timeseries.objects.count()
        form = UploadTimeseriesForm(
            initial={
                "name": f"test_timeserie{n}",
                "ts_type": "source",
                "start_time": "2023-01-01",
                "end_time": "2023-01-31",
                "open_source": True,
                "units": "kWh",
            }
        )
        context = {"form": form}

        return render(request, "asset/upload_timeseries.html", context)

    elif request.method == "POST":
        qs = request.POST
        form = UploadTimeseriesForm(qs)

        if form.is_valid():
            ts = form.save(commit=False)
            ts.user = request.user


@json_view
@login_required
@require_http_methods(["GET"])
def get_timeseries(request, ts_id=None):
    if request.method == "GET":
        if ts_id is not None:
            ts = Timeseries.objects.get(id=ts_id)
            # only a scalar timeseries needs a scenario, to know how manytimesteps to expand its single value to
            scenario = None
            if ts.ts_type == "scalar":
                scenario_id = request.GET.get("scenario_id")
                if scenario_id is not None:
                    scenario = get_object_or_404(Scenario, id=scenario_id)
                elif ts.scenario.exists():
                    scenario = ts.scenario.first()
            generation_parameters = ts.generation_parameters
            units = {}
            labels = {}
            if generation_parameters and ts.asset_type in CUSTOM_TIMESERIES_FORMS:
                form_prefix = f"{CUSTOM_TIMESERIES_FORMS[ts.asset_type].__name__}_"
                parameter_labels = [
                    f"{form_prefix}{param}" for param in generation_parameters.keys()
                ]

                units = {
                    key.replace(form_prefix, ""): val
                    for key, val in get_field_units(parameter_labels).items()
                }
                labels = {
                    key.replace(form_prefix, ""): val
                    for key, val in get_field_labels(parameter_labels).items()
                }
            return JsonResponse(
                {
                    "values": ts.get_values(scenario),
                    "ts_type": ts.ts_type,
                    "generation_parameters": generation_parameters,
                    "units": units,
                    "labels": labels,
                }
            )


@json_view
@login_required
@require_http_methods(["GET"])
def get_constant_timeseries_id(request, ts_length=None, value=None):
    if request.method == "GET":
        if value is not None:
            ts_name = f"constant value = {float(value)}"
            ts_qs = (
                Timeseries.objects.filter(user=request.user)
                .filter(name=ts_name)
                .filter(ts_type="scalar")
            )
            if ts_qs.exists():
                if ts_qs.count() > 1:
                    logging.error(
                        f"There are more than one timeseries of constant value ({float(value)}) with a length of {ts_length}: Timeseries.objects.filter(name={ts_name},user__id={request.user.id})"
                    )
                return JsonResponse({"id": ts_qs.first().id})
            else:
                return JsonResponse({"id": None})


# region Asset


@login_required
@require_http_methods(["GET"])
def get_asset_create_form(request, scen_id=0, asset_type_name="", asset_uuid=None):
    scenario = Scenario.objects.get(id=scen_id)

    # Message for asset_type specific form
    # if ... in asset_type_name:
    #     msg = _(
    #         ""
    #     )
    #     messages.warning(request, msg)

    # collect the information about the connected nodes in the GUI
    input_output_mapping = {
        "inputs": json.loads(request.GET.get("inputs", "[]")),
        "outputs": json.loads(request.GET.get("outputs", "[]")),
    }

    energy_carrier = request.GET.get("energy_carrier", "Electricity")
    if asset_type_name == "bus":
        if asset_uuid:
            existing_bus = get_object_or_404(Bus, pk=asset_uuid)
            form = BusForm(asset_type=asset_type_name, instance=existing_bus)
        else:
            bus_list = Bus.objects.filter(scenario=scenario)
            n_bus = len(bus_list)
            default_name = f"{asset_type_name}-{n_bus}"
            form = BusForm(
                asset_type=asset_type_name,
                initial={"name": default_name, "type": energy_carrier.title()},
            )
        return render(request, "asset/bus_create_form.html", {"form": form})

    else:  # all other assets
        if asset_uuid:
            existing_asset = get_asset_or_404(asset_type_name, asset_uuid)
            form = asset_form_factory(
                asset_type=asset_type_name,
                instance=existing_asset,
                input_output_mapping=input_output_mapping,
                proj_id=scenario.project.id,
                scenario_id=scenario.id,
            )

            input_timeseries_data = ""

            if hasattr(existing_asset, "input_timeseries"):
                if existing_asset.input_timeseries is not None:
                    input_timeseries_data = existing_asset.input_timeseries.values

        else:
            AssetModel = ASSET_MAPPING.get(asset_type_name, Asset)
            n_asset = AssetModel.objects.filter(
                asset_type__asset_type=asset_type_name, scenario=scenario
            ).count()
            default_name = f"{asset_type_name}-{n_asset}"
            form = asset_form_factory(
                asset_type=asset_type_name,
                initial={"name": default_name},
                input_output_mapping=input_output_mapping,
                proj_id=scenario.project.id,
                scenario_id=scenario.id,
            )
            input_timeseries_data = ""

        # these are the assets for which a function to create a custom timeseries is available via eesyplan
        custom_form_assets = CUSTOM_TIMESERIES_FORMS.keys()
        context = {
            "form": form,
            "asset_type_name": asset_type_name,
            "input_timeseries_data": input_timeseries_data,
            "input_timeseries_timestamps": json.dumps(
                scenario.get_timestamps(json_format=True)
            ),
            "custom_form_assets": custom_form_assets,
            "show_input_timeseries": True,
            "show_cop_calculator": asset_type_name == "heat_pump",
        }

        return render(request, "asset/asset_create_form.html", context)


@login_required
@require_http_methods(["POST"])
def asset_create_or_update(request, scen_id=0, asset_type_name="", asset_uuid=None):
    if asset_type_name == "bus":
        answer = handle_bus_form_post(request, scen_id, asset_type_name, asset_uuid)
    else:  # all assets
        answer = handle_asset_form_post(request, scen_id, asset_type_name, asset_uuid)
    return answer


@json_view
@login_required
@require_http_methods(["GET"])
def asset_connection_ports_mapping(request, asset_type_name=None):
    if asset_type_name is not None:
        asset_type = get_object_or_404(AssetType, asset_type=asset_type_name)
        return JsonResponse(asset_type.connection_ports, status=200)
    else:
        return JsonResponse({"success": False}, status=422)


@json_view
@login_required
@require_http_methods(["GET"])
def asset_connection_ports_number(request, asset_type_name=None):
    if asset_type_name is not None:
        asset_type = get_object_or_404(AssetType, asset_type=asset_type_name)
        return JsonResponse(
            {"inputs": asset_type.n_inputs, "outputs": asset_type.n_outputs}, status=200
        )
    else:
        return JsonResponse({"success": False}, status=422)


@json_view
@login_required
@require_http_methods(["GET"])
def asset_connection_ports_info(request, asset_type_name=None):
    energy_carrier = request.GET.get("energy_carrier", "Electricity").title()
    if asset_type_name is not None:
        if asset_type_name == "bus":
            # TODO, busses must be updated upon bus type (or direclty draggable as correct type)
            answer = JsonResponse(
                {
                    "nodeInputs": 1,
                    "nodeOutputs": 1,
                    "portMapping": {
                        "input_1": ["input", energy_carrier],
                        "output_1": ["output", energy_carrier],
                    },
                    "energyCarrier": energy_carrier,
                },
                status=200,
            )
        else:
            asset_type = get_object_or_404(AssetType, asset_type=asset_type_name)
            answer = JsonResponse(
                {
                    "nodeInputs": asset_type.n_inputs,
                    "nodeOutputs": asset_type.n_outputs,
                    "portMapping": asset_type.connection_ports,
                },
                status=200,
            )
    else:
        answer = JsonResponse({"success": False}, status=422)
    return answer


@login_required
@require_http_methods(["GET"])
def get_timeseries_create_form(request, scen_id=0, asset_type_name=""):
    if asset_type_name not in CUSTOM_TIMESERIES_FORMS:
        logger.error(
            "The given asset type does not have a custom timeseries creation form"
        )
        raise Http404()
    form = CUSTOM_TIMESERIES_FORMS[asset_type_name]
    context = {"form": form}

    return render(request, "asset/asset_subform.html", context)


@login_required
@require_http_methods(["POST"])
def custom_timeseries_create(request, scen_id=0, asset_type_name="", asset_uuid=None):
    from oemof.eesyplan.importer.create_timeseries_pv import (
        create_pv_production_timeseries,
    )
    from oemof.eesyplan.importer.heat_demand import create_heat_demand

    if asset_uuid:
        existing_asset = get_object_or_404(Asset, unique_id=asset_uuid)
    custom_form = CUSTOM_TIMESERIES_FORMS[asset_type_name]
    form = custom_form(request.POST, request.FILES)

    custom_timeseries_functions = {
        "pv_plant": create_pv_production_timeseries,
        "heat_demand": create_heat_demand,
    }

    scenario = get_object_or_404(Scenario, id=scen_id) if int(scen_id) else None
    if form.is_valid():
        try:
            cleaned_data = form.cleaned_data
            custom_ts_fun = custom_timeseries_functions[asset_type_name]
            if asset_type_name == "heat_demand":
                # outdoor_temperature is excluded from the saved generation parameters:
                # it can itself be a full timeseries and we don't want to save a whole
                # other timeseries as metadata
                generation_parameters = {
                    key: value
                    for key, value in cleaned_data.items()
                    if key != "outdoor_temperature"
                }

                num_timesteps = (
                    scenario.get_num_timesteps if scenario else HOURS_PER_YEAR
                )
                outdoor_temperature = cleaned_data.get("outdoor_temperature")
                if outdoor_temperature is not None and not isinstance(
                    outdoor_temperature, list
                ):
                    cleaned_data["outdoor_temperature"] = [
                        outdoor_temperature
                    ] * num_timesteps

            elif asset_type_name == "pv_plant":
                # set the generation parameters, neglect timeseries and set only file name as reference
                generation_parameters = {}
                for key, value in cleaned_data.items():
                    if key == "weather_file":
                        generation_parameters[key] = cleaned_data["weather_file"][
                            "file_name"
                        ]
                    else:
                        generation_parameters[key] = value

                # pop the weather data from the file dictionary to match the keys to the generation function arguments
                for param, data in cleaned_data["weather_file"].items():
                    if param != "file_name":
                        cleaned_data[param] = data
                cleaned_data.pop("weather_file")

                # add latitude and longitude to the generation parameters
                for attr in ["latitude", "longitude"]:
                    if scenario:
                        cleaned_data[attr] = getattr(scenario.project, attr)
                    else:
                        # for the dashboard
                        cleaned_data[attr] = float(request.POST[attr])

            timeseries = custom_ts_fun(**cleaned_data)
            form_prefix = f"{custom_form.__name__}_"
            parameter_labels = [
                f"{form_prefix}{param}" for param in generation_parameters.keys()
            ]

            # pass the units and labels back removing the form prefix that is needed to fetch them from the PARAMETERS dict
            units = {
                key.replace(form_prefix, ""): val
                for key, val in get_field_units(parameter_labels).items()
            }
            labels = {
                key.replace(form_prefix, ""): val
                for key, val in get_field_labels(parameter_labels).items()
            }

            return JsonResponse(
                {
                    "success": True,
                    "timeseries": timeseries.values.tolist(),
                    "generation_parameters": generation_parameters,
                    "units": units,
                    "labels": labels,
                },
                status=200,
            )
        except Exception:
            logger.exception(
                "Failed to compute custom timeseries for asset type %s",
                asset_type_name,
            )
            return JsonResponse({"success": False}, status=422)

    logger.warning("The submitted asset has erroneous field values.")

    form_html = get_template("asset/asset_subform.html")
    return JsonResponse(
        {"success": False, "form_html": form_html.render({"form": form})}, status=422
    )


@login_required
@require_http_methods(["POST"])
def timeseries_save_custom(request):
    try:
        payload = json.loads(request.POST.get("payload", ""))
    except json.JSONDecodeError:
        return HttpResponseBadRequest("Invalid payload")

    asset_type_name = payload.get("asset_type_name")
    values = payload.get("values")
    if (
        asset_type_name not in CUSTOM_TIMESERIES_FORMS
        or not isinstance(values, list)
        or not values
        or not all(isinstance(v, (int, float)) for v in values)
    ):
        return HttpResponseBadRequest("Invalid timeseries")

    new_timeseries = Timeseries.objects.create(
        user=request.user,
        name=payload.get("name") or f"Created timeseries ({asset_type_name})",
        values=values,
        ts_type=AssetType.objects.get(asset_type=asset_type_name).mvs_type,
        asset_type=ASSET_TO_TIMESERIES_ASSET_TYPE.get(asset_type_name, asset_type_name),
        open_source=False,
        generation_parameters=payload.get("generation_parameters"),
    )

    context = timeseries_build_context(request, new_timeseries.pk)
    table_html = render_to_string("asset/timeseries_table.html", context, request)
    summary_html = render_to_string("asset/timeseries_summary.html", context, request)
    details_html = render_to_string(
        "asset/timeseries_detail_panel.html", context, request
    )
    return HttpResponse(table_html + summary_html + details_html)


@login_required
@require_http_methods(["GET"])
def get_asset_cops_form(request, scen_id=0, asset_type_name="", asset_uuid=None):
    opts = {}
    if asset_uuid:
        existing_asset = get_asset_or_404(asset_type_name, asset_uuid)
        existing_cop = COPCalculator.objects.filter(asset=existing_asset)
        if existing_cop.exists():
            opts["instance"] = existing_cop.get()
    context = {"form": COPCalculatorForm(**opts)}

    return render(request, "asset/asset_subform.html", context)


@login_required
@require_http_methods(["POST"])
def asset_cops_create_or_update(
    request, scen_id=0, asset_type_name="", asset_uuid=None
):
    # collect the information about the connected nodes in the GUI

    opts = {}
    if asset_uuid:
        existing_asset = get_asset_or_404(asset_type_name, asset_uuid)
        existing_cop = COPCalculator.objects.filter(asset=existing_asset)
        if existing_cop.exists():
            opts["instance"] = existing_cop.get()
    form = COPCalculatorForm(request.POST, request.FILES, **opts)

    scenario = get_object_or_404(Scenario, id=scen_id)
    if form.is_valid():
        cop = form.save(commit=False)
        cop.scenario = scenario
        cop.mode = asset_type_name
        if asset_uuid:
            cop.asset = existing_asset
            cop_ts = existing_asset.cop
        else:
            cop_ts = Timeseries(asset_type="heat_pump", scenario=scenario)
        cop.save()

        try:
            cops = cop.calc_cops()

            if isinstance(cops, list):
                cop_ts.name = "cop_calculated"
                cop_ts.ts_type = "timeseries"
                cop_ts.values = cops
                cop_ts.save()
                ts_type = "timeseries"
            else:
                ts_type = "scalar"
            return JsonResponse(
                {
                    "success": True,
                    "cop_id": cop.id,
                    "cops": json.dumps(cops),
                    "ts_id": cop_ts.id,
                    "name": cop_ts.name,
                    "ts_type": ts_type,
                },
                status=200,
            )
        except:
            return JsonResponse({"success": False, "cop_id": cop.id}, status=422)

    logger.warning("The submitted asset has erroneous field values.")

    form_html = get_template("asset/asset_subform.html")
    return JsonResponse(
        {"success": False, "form_html": form_html.render({"form": form})}, status=422
    )


# endregion Asset


# region MVS JSON Related


@json_view
@login_required
@require_http_methods(["GET"])
@user_has_read_rights
def view_mvs_data_input(request, scen_id=0, testing=False):
    if scen_id == 0:
        return JsonResponse(
            {"status": "error", "error": "No scenario id provided"},
            status=500,
            content_type="application/json",
        )
    # Load scenario
    scenario = Scenario.objects.get(id=scen_id)
    try:
        data_clean = format_scenario_for_mvs(scenario, testing)
    except Exception as e:
        logger.error(
            f"Scenario Serialization ERROR! User: {scenario.project.user.username}. Scenario Id: {scenario.id}. Thrown Exception: {traceback.format_exc()}."
        )
        return JsonResponse(
            {"error": f"Scenario Serialization ERROR! Thrown Exception: {e}."},
            status=500,
            content_type="application/json",
        )

    return JsonResponse(data_clean, status=200, content_type="application/json")


@json_view
@login_required
@require_http_methods(["GET"])
def test_mvs_data_input(request, scen_id=0):
    return view_mvs_data_input(request, scen_id=scen_id, testing=True)


@json_view
@user_has_read_rights
@require_http_methods(["GET"])
def usecase_mvs_data_input(request, scen_id=0):
    return view_mvs_data_input(request, scen_id=scen_id, testing=True)


@json_view
@login_required
@require_http_methods(["GET"])
@user_has_read_rights
def view_ezp_data_input(request, scen_id=0, testing=False):
    if scen_id == 0:
        return JsonResponse(
            {"status": "error", "error": "No scenario id provided"},
            status=500,
            content_type="application/json",
        )
    # Load scenario
    scenario = Scenario.objects.get(id=scen_id)

    if testing is True:
        number = 3
    else:
        number = None

    json_dp = scenario.to_jsonified_datapackage(number=number)

    return JsonResponse(json_dp, status=200, content_type="application/json")


@json_view
@login_required
@require_http_methods(["GET"])
def test_ezp_data_input(request, scen_id=0):
    return view_ezp_data_input(request, scen_id=scen_id, testing=True)


# End-point to send MVS simulation request
# @json_view
@login_required
@require_http_methods(["GET", "POST"])
@user_has_edit_rights
def request_mvs_simulation(request, scen_id=0):
    if scen_id == 0:
        answer = JsonResponse(
            {"status": "error", "error": "No scenario id provided"},
            status=500,
            content_type="application/json",
        )
    # Load scenario
    scenario = Scenario.objects.get(pk=scen_id)
    # try:
    data_clean = format_scenario_for_mvs(scenario)
    # err = 1/0
    # except Exception as e:
    #     error_msg = f"Scenario Serialization ERROR! User: {scenario.project.user.username}. Scenario Id: {scenario.id}. Thrown Exception: {e}."
    #     logger.error(error_msg)
    #     messages.error(request, error_msg)
    #     answer = JsonResponse(
    #         {"error": f"Scenario Serialization ERROR! Thrown Exception: {e}."},
    #         status=500,
    #         content_type="application/json",
    #     )

    if request.method == "POST":
        output_lp_file = request.POST.get("output_lp_file", None)
        if output_lp_file == "on":
            data_clean["simulation_settings"]["output_lp_file"] = "true"

    # Make simulation request to MVS
    results = mvs_simulation_request(data_clean)

    if results is None:
        error_msg = "Could not communicate with the simulation server."
        logger.error(error_msg)
        messages.error(request, error_msg)
        # TODO redirect to prefilled feedback form / bug form
        answer = JsonResponse(
            {"status": "error", "error": error_msg},
            status=407,
            content_type="application/json",
        )
    else:
        # delete existing simulation
        Simulation.objects.filter(scenario_id=scen_id).delete()

        # Create empty Simulation model object
        simulation = Simulation(
            start_date=datetime.datetime.now(), scenario_id=scen_id, server="MVS"
        )

        simulation.mvs_token = results["id"] if results["id"] else None

        if "status" in results.keys() and (
            results["status"] == DONE or results["status"] == ERROR
        ):
            simulation.status = results["status"]
            simulation.results = json.dumps(results["results"])
            simulation.dp_results = json.dumps(results["results"]["raw_results"])
            simulation.end_date = datetime.datetime.now()
        else:  # PENDING
            simulation.status = results["status"]

        simulation.elapsed_seconds = (
            datetime.datetime.now() - simulation.start_date
        ).seconds

        # validate_dp_results(simulation.dp_results)
        simulation.save()

        answer = HttpResponseRedirect(
            reverse("scenario_review", args=[scenario.project.id, scen_id])
        )

    return answer


@login_required
@require_http_methods(["GET", "POST"])
@user_has_edit_rights
def request_ezp_simulation(request, scen_id=0):
    if scen_id == 0:
        answer = JsonResponse(
            {"status": "error", "error": "No scenario id provided"},
            status=500,
            content_type="application/json",
        )
    # Load scenario
    scenario = Scenario.objects.get(pk=scen_id)
    json_dp = scenario.to_jsonified_datapackage(store_database_record=True)

    # if request.method == "POST":
    #     output_lp_file = request.POST.get("output_lp_file", None)
    #     if output_lp_file == "on":
    #         data_clean["simulation_settings"]["output_lp_file"] = "true"

    # Make simulation request to eesyplan server
    results = ezp_simulation_request(json_dp)

    if results is None:
        error_msg = "Could not communicate with the simulation server."
        logger.error(error_msg)
        messages.error(request, error_msg)
        # TODO redirect to prefilled feedback form / bug form
        answer = JsonResponse(
            {"status": "error", "error": error_msg},
            status=407,
            content_type="application/json",
        )
    else:
        # delete existing simulation
        Simulation.objects.filter(scenario_id=scen_id).delete()

        # Create empty Simulation model object
        simulation = Simulation(
            start_date=datetime.datetime.now(), scenario_id=scen_id, server="EZP"
        )

        simulation.mvs_token = (
            results["id"] if results["id"] else None
        )  # TODO change token

        if "status" in results.keys() and (
            results["status"] == DONE or results["status"] == ERROR
        ):
            simulation.status = results["status"]
            simulation.results = results["results"]
            simulation.end_date = datetime.datetime.now()
        else:  # PENDING
            simulation.status = results["status"]
            # create a task which will update simulation status
            # create_or_delete_simulation_scheduler(mvs_token=simulation.mvs_token)

        simulation.elapsed_seconds = (
            datetime.datetime.now() - simulation.start_date
        ).seconds
        simulation.save()

        answer = HttpResponseRedirect(
            reverse("scenario_review", args=[scenario.project.id, scen_id])
        )

    return answer


@json_view
@login_required
@require_http_methods(["POST"])
def update_simulation_rating(request):
    try:
        simulation = Simulation.objects.filter(
            scenario_id=request.POST["scen_id"]
        ).first()
        simulation.user_rating = request.POST["user_rating"]
        simulation.save()
        return JsonResponse(
            {"success": True}, status=200, content_type="application/json"
        )
    except Exception as e:
        return JsonResponse(
            {"success": False, "cause": str(e)},
            status=200,
            content_type="application/json",
        )


@json_view
@login_required
@require_http_methods(["GET"])
def fetch_simulation_results(request, sim_id):
    simulation = get_object_or_404(Simulation, id=sim_id)
    are_result_ready = fetch_ezp_simulation_results(simulation)
    return JsonResponse(
        dict(areResultReady=are_result_ready),
        status=200,
        content_type="application/json",
    )


@login_required
@require_http_methods(["GET"])
def reparse_simulation_results(request, sim_id):
    simulation = get_object_or_404(Simulation, id=sim_id)
    answer = fetch_ezp_simulation_results(simulation, force_fetch=True)
    if isinstance(answer, bool) and simulation.status == DONE:
        parse_ezp_results(simulation, simulation.results)
        messages.info(request, _("The reparsing was successful"))
    else:
        messages.error(request, _("The reparsing could not happend due to : ") + answer)
    return HttpResponseRedirect(
        reverse(
            "scenario_review",
            args=[simulation.scenario.project.id, simulation.scenario.id],
        )
    )


@json_view
@login_required
@require_http_methods(["GET"])
def fetch_sensitivity_analysis_results(request, sa_id):
    sa_item = get_object_or_404(SensitivityAnalysis, id=sa_id)
    are_result_ready = fetch_mvs_sa_results(sa_item)
    return JsonResponse(
        dict(areResultReady=are_result_ready),
        status=200,
        content_type="application/json",
    )


@login_required
@require_http_methods(["GET"])
@user_is_owner
def simulation_cancel(request, scen_id):
    scenario = get_object_or_404(Scenario, id=scen_id)
    qs = Simulation.objects.filter(scenario=scen_id)
    if qs.exists():
        scenario.simulation.delete()

    return HttpResponseRedirect(
        reverse("scenario_review", args=[scenario.project.id, scen_id])
    )


# endregion MVS JSON Related
