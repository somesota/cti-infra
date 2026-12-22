"""Modules folder of `make lab-test`: one dummy family, for the fake C2 of the lab network only."""
from .labdummy.labdummy import LabDummy

trackers = {
    "labdummy": LabDummy,
}
