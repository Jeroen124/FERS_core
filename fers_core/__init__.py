from .nodes.node import Node
from .nodes.nodalmass import NodalMass
from .members.member import Member
from .members.enums import MemberType
from .fers.fers import FERS, SolveWarning
from .members.material import ConcreteProperties, Material, OrthotropicPlateMaterial, TimberProperties
from .members.material_library import MaterialLibrary
from .members.reinforcement import SectionReinforcement, us_bar
from .members.section import Section
from .members.shapepath import ShapePath
from .members.memberset import MemberSet
from .members.bucklingrestraint import BucklingRestraint
from .supports.nodalsupport import NodalSupport
from .loads.loadcase import LoadCase
from .loads.loadcombination import LoadCombination
from .loads.enums import LimitState
from .loads.nodalload import NodalLoad
from .loads.nodalmoment import NodalMoment
from .loads.distributedload import DistributedLoad
from .loads.surfaceload import SurfaceLoad, SurfaceLoadVertex
from .loads.memberpointload import MemberPointLoad
from .loads.memberpointmoment import MemberPointMoment
from .loads.platepressure import PlatePressure
from .loads.solidload import SolidLoad
from .loads.temperatureload import TemperatureLoad
from .plates.plate import Plate, PlateElement
from .plates.platesurface import PlateSurface, PlateVertex
from .plates.components import (
    PlateBehavior,
    PlateElementShape,
    PlateMeshSettings,
    PlateMeshDivisions,
    PlateMeshMethod,
    PlateOpening,
    PlateStiffnessModifiers,
    PlateTheory,
    PlaneState,
)
from .plates.reinforcement import PlateReinforcement
from .solids import SolidBody, SolidFace, SolidFaceSize, SolidSupport
from .geometry.workaxis import WorkAxis
from .geometry.workplane import WorkPlane
from .entities.entitygroup import EntityGroup
from .imperfections.imperfectioncase import ImperfectionCase
from .imperfections.swayimperfection import SwayImperfection
from .imperfections.translationimperfection import TranslationImperfection
from .loads.distributionshape import DistributionShape
from .supports.supportcondition import SupportCondition
from .supports.supportcondition import SupportConditionType
from .supports.stiffness_curve import ForceComponent, StiffnessCurveConfig
from .settings.analysis_options import (
    AnalysisOptions,
    AnalysisOrder,
    Dimensionality,
    NonlinearMethod,
    PdeltaFormulation,
    PdeltaMode,
    ResultBlock,
    RigidStrategy,
)
from .settings.enums import MassFormulation
from .result_requests import ResultRequest
from .settings.eigen_analysis import (
    BucklingAnalysisSettings,
    ModalAnalysisSettings,
    SeismicAnalysisSettings,
)
from .settings.time_history import GroundMotion, TimeHistoryAnalysisSettings
from .members.memberhinge import MemberHinge
from .members.releaseaxes import ReleaseAxes
from .members.scissorhinge import ScissorHinge
from .members.moment_rotation import CurveEndBehaviour, MomentRotationCurve
from .results.resultsbundle import ResultsBundle
from .results.singleresults import SingleResults
from .results.member import MemberResult
from .results.nodes import NodeDisplacement, NodeForces, ReactionNodeResult
from .results.solid import SolidMesh, SolidResult
from .cloud import FersCloudClient
from .sections.steel_sections_en import resolve_section, list_sections, section_catalogue, hollow_standard
from .builders import create_beam, check_beam, check_strut


def __getattr__(name: str):
    if name == "ModelRenderer":
        from .visualization.model_renderer import ModelRenderer

        globals()["ModelRenderer"] = ModelRenderer
        return ModelRenderer
    if name == "ResultRenderer":
        from .visualization.result_renderer import ResultRenderer

        globals()["ResultRenderer"] = ResultRenderer
        return ResultRenderer
    raise AttributeError(f"module 'fers_core' has no attribute {name!r}")


# ModelRenderer and ResultRenderer stay out: a star import would load them, and they need FERS[plot].
__all__ = [
    "AnalysisOptions",
    "AnalysisOrder",
    "Dimensionality",
    "DistributedLoad",
    "DistributionShape",
    "FERS",
    "FersCloudClient",
    "ForceComponent",
    "GroundMotion",
    "ImperfectionCase",
    "LoadCase",
    "LoadCombination",
    "LimitState",
    "Material",
    "OrthotropicPlateMaterial",
    "MaterialLibrary",
    "EntityGroup",
    "Member",
    "MemberType",
    "CurveEndBehaviour",
    "MemberHinge",
    "MomentRotationCurve",
    "MemberPointLoad",
    "MemberPointMoment",
    "MemberResult",
    "MassFormulation",
    "MemberSet",
    "ModalAnalysisSettings",
    "BucklingAnalysisSettings",
    "BucklingRestraint",
    "PlateElement",
    "PlatePressure",
    "PlateBehavior",
    "PlateElementShape",
    "PlateMeshSettings",
    "PlateMeshDivisions",
    "PlateMeshMethod",
    "PlateOpening",
    "PlateStiffnessModifiers",
    "PlateTheory",
    "PlaneState",
    "TimberProperties",
    "ConcreteProperties",
    "SectionReinforcement",
    "us_bar",
    "PlateReinforcement",
    "WorkAxis",
    "WorkPlane",
    "Node",
    "NodalMass",
    "Plate",
    "PlateSurface",
    "PlateVertex",
    "NodeDisplacement",
    "NodeForces",
    "NodalLoad",
    "NodalMoment",
    "NodalSupport",
    "NonlinearMethod",
    "PdeltaFormulation",
    "PdeltaMode",
    "ReactionNodeResult",
    "ReleaseAxes",
    "ResultBlock",
    "ResultRequest",
    "ResultsBundle",
    "RigidStrategy",
    "ScissorHinge",
    "Section",
    "SeismicAnalysisSettings",
    "SurfaceLoad",
    "SurfaceLoadVertex",
    "list_sections",
    "resolve_section",
    "section_catalogue",
    "hollow_standard",
    "ShapePath",
    "SolidBody",
    "SolidFace",
    "SolidFaceSize",
    "SolidLoad",
    "SolidMesh",
    "SolidResult",
    "SolidSupport",
    "SolveWarning",
    "SingleResults",
    "StiffnessCurveConfig",
    "SupportCondition",
    "SupportConditionType",
    "SwayImperfection",
    "TemperatureLoad",
    "TimeHistoryAnalysisSettings",
    "TranslationImperfection",
    "check_beam",
    "check_strut",
    "create_beam",
]
