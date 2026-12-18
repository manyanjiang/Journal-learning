"""Application-focused selection for the AI topic."""
import re

LABEL = "人工智能与科学应用"
AI = r"\b(?:ai|artificial intelligence|machine learning|deep learning|neural networks?|reinforcement learning|foundation models?|large language models?|llms?|geoai|chatgpt|generative ai|graph neural networks?|random forest|xgboost)\b"
COMPUTE = r"data cent(?:er|re)s?|computing infrastructure|hyperscale computing"
IMPACT = r"electricity|energy demand|water (?:use|consumption|footprint)|power demand|carbon footprint|emissions|environmental (?:impact|footprint)|siting|energy consumption|power grid|energy|carbon|heat recovery|water consumption|decarboni[sz]|cooling|power consumption"
CLIMATE = r"climate|low carbon|decarboni[sz]|carbon (?:capture|removal|neutral|storage|accounting|emission|monitoring|sequestration)|net.zero|renewable|energy (?:system|transition|planning|policy|forecast|storage|efficiency|management|demand)|solar (?:energy|power|irradiance)|wind (?:power|energy|resource|farm|speed)|electricity|power grid|power system|photovoltaic|green hydrogen|earth (?:system|observation)|weather|heatwave|flood (?:risk|forecast)|geospatial|geoai|remote sensing|land use|integrated assessment model|mitigation scenario|greenhouse gas|methane emissions|\b(?:gcam|ccus|beccs|cdr)\b"
SOCIETY = r"labou?r market|employment|jobs|economic growth|inequality|digital divide|labou?r productivity|governance|public policy|education|global south|sustainable development"
SCIENCE = r"scientific (?:discovery|research|workflow|computing|productivity)|ai for science|ai scientist|research automation|research workflow|academic writing|research agent|science automation|environmental research|empirical research|scientific discoveries|grant reviews|research.oriented|in science|of science|research needs"


def application(title, abstract=""):
    title = title.replace("-", " ")
    text = title + " " + (abstract or "").replace("-", " ")
    def find(pattern, source=text):
        return re.search(pattern, source, re.I)

    if find(COMPUTE) and find(IMPACT) and find(COMPUTE + "|" + IMPACT, title):
        return find(COMPUTE).group(), 7
    ai = find(AI)
    if not ai or (find(r"benchmarking|model compression|quantization|pruning|fine tuning", title) and not find(IMPACT, title)):
        return None
    for pattern, points in [(CLIMATE, 9), (r"carbon (?:impact|footprint)|environmental (?:impact|footprint)|sustainability|green ai|energy consumption of ai|water footprint|waste heat", 7),
                            (SOCIETY, 5), (SCIENCE, 3)]:
        if find(pattern) and (find(AI, title) or find(pattern, title)):
            return ai.group(), points
    return None
