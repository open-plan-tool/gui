import logging
from concurrent.futures import ThreadPoolExecutor

from epa.celery_config import app

from projects.constants import PENDING
from projects.models import Simulation
from projects.requests import fetch_ezp_simulation_results, parse_ezp_results

logger = logging.getLogger(__name__)


def check_simulation(simulation):
    previous_status = simulation.status

    fetch_ezp_simulation_results(simulation)

    simulation.refresh_from_db(fields=["status"])

    if simulation.status != previous_status:
        simulation.refresh_from_db()
        parse_ezp_results(simulation, simulation.results)


@app.task
def check_simulation_objects():
    pending_simulations = Simulation.objects.filter(status=PENDING)

    if not pending_simulations.exists():
        logger.debug("No pending simulations found.")
        return

    with ThreadPoolExecutor() as pool:
        pool.map(check_simulation, pending_simulations)

    logger.debug("Finished round for checking Simulation objects status.")
