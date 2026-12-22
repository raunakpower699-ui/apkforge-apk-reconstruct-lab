"""Turn a decoded manifest DOM into structured analysis output."""
from __future__ import annotations

from dataclasses import dataclass, field

from .arsc import ResourceTable
from .axml import AxmlDocument, XmlNode

COMPONENT_TAGS = ("activity", "activity-alias", "service", "receiver", "provider")


@dataclass
class Component:
    kind: str
    name: str
    exported: bool | None = None
    enabled: bool | None = None
    permission: str | None = None
    process: str | None = None
    launch_mode: str | None = None
    intent_filters: list[dict] = field(default_factory=list)
    meta_data: list[dict] = field(default_factory=list)
    authorities: str | None = None
    target_activity: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


@dataclass
class ManifestAnalysis:
    package: str = ""
    version_name: str | None = None
    version_code: int | None = None
    min_sdk: int | None = None
    target_sdk: int | None = None
    max_sdk: int | None = None
    compile_sdk: str | None = None
    application_label: str | None = None
    application_icon: str | None = None
    application_theme: str | None = None
    debuggable: bool = False
    allow_backup: bool | None = None
    uses_cleartext: bool | None = None
    shared_user_id: str | None = None
    permissions: list[str] = field(default_factory=list)
    declared_permissions: list[dict] = field(default_factory=list)
    features: list[dict] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    application_meta_data: list[dict] = field(default_factory=list)
    deep_links: list[dict] = field(default_factory=list)
    queries: list[dict] = field(default_factory=list)
    launcher_activities: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ helpers
    def components_of(self, kind: str) -> list[Component]:
        return [c for c in self.components if c.kind == kind]

    def to_dict(self) -> dict:
        return {
            "package": self.package,
            "versionName": self.version_name,
            "versionCode": self.version_code,
            "minSdkVersion": self.min_sdk,
            "targetSdkVersion": self.target_sdk,
            "maxSdkVersion": self.max_sdk,
            "compileSdk": self.compile_sdk,
            "application": {
                "label": self.application_label,
                "icon": self.application_icon,
                "theme": self.application_theme,
                "debuggable": self.debuggable,
                "allowBackup": self.allow_backup,
                "usesCleartextTraffic": self.uses_cleartext,
                "sharedUserId": self.shared_user_id,
                "metaData": self.application_meta_data,
            },
            "permissions": self.permissions,
            "declaredPermissions": self.declared_permissions,
            "features": self.features,
            "components": [c.to_dict() for c in self.components],
            "deepLinks": self.deep_links,
            "queries": self.queries,
            "launcherActivities": self.launcher_activities,
            "warnings": self.warnings,
        }

    def components_dict(self) -> dict:
        return {
            "activities": [c.to_dict() for c in self.components_of("activity")]
            + [c.to_dict() for c in self.components_of("activity-alias")],
            "services": [c.to_dict() for c in self.components_of("service")],
            "receivers": [c.to_dict() for c in self.components_of("receiver")],
            "providers": [c.to_dict() for c in self.components_of("provider")],
        }


def _int_or_none(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value, 0)
    except ValueError:
        return None


def _bool_or_none(value: str | None) -> bool | None:
    if value is None:
        return None
    return value.strip().lower() in {"true", "1"}


def _intent_filters(node: XmlNode) -> list[dict]:
    filters: list[dict] = []
    for f in node.findall("intent-filter"):
        entry: dict = {"actions": [], "categories": [], "data": []}
        for child in f.children:
            if child.tag == "action":
                entry["actions"].append(child.attr("name") or "")
            elif child.tag == "category":
                entry["categories"].append(child.attr("name") or "")
            elif child.tag == "data":
                entry["data"].append({a.name: a.value for a in child.attributes})
        entry["priority"] = _int_or_none(f.attr("priority"))
        filters.append(entry)
    return filters


def _meta_data(node: XmlNode) -> list[dict]:
    out = []
    for m in node.findall("meta-data"):
        out.append(
            {
                "name": m.attr("name"),
                "value": m.attr("value", None) or m.attr("resource"),
            }
        )
    return out


def analyse_manifest(doc: AxmlDocument, table: ResourceTable | None) -> ManifestAnalysis:
    if doc.root is None:
        from ..errors import ErrorCode, LabError

        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, "Manifest has no root element.")
    root = doc.root
    if root.tag != "manifest":
        from ..errors import ErrorCode, LabError

        raise LabError(ErrorCode.MANIFEST_UNPARSEABLE, f"Root element is <{root.tag}>, expected <manifest>.")
    m = ManifestAnalysis()
    m.package = root.attr("package", None) or ""
    m.version_name = root.attr("versionName")
    m.version_code = _int_or_none(root.attr("versionCode"))
    m.shared_user_id = root.attr("sharedUserId")
    m.compile_sdk = root.attr("compileSdkVersion", None) or root.attr("platformBuildVersionCode", None)

    sdk = root.find("uses-sdk")
    if sdk is not None:
        m.min_sdk = _int_or_none(sdk.attr("minSdkVersion"))
        m.target_sdk = _int_or_none(sdk.attr("targetSdkVersion"))
        m.max_sdk = _int_or_none(sdk.attr("maxSdkVersion"))

    for perm in root.findall("uses-permission"):
        name = perm.attr("name")
        if name:
            m.permissions.append(name)
    for perm in root.findall("uses-permission-sdk-23"):
        name = perm.attr("name")
        if name:
            m.permissions.append(name)
    for dp in root.findall("permission"):
        m.declared_permissions.append(
            {
                "name": dp.attr("name"),
                "protectionLevel": dp.attr("protectionLevel"),
                "label": dp.attr("label"),
            }
        )
    for feat in root.findall("uses-feature"):
        m.features.append(
            {
                "name": feat.attr("name", None),
                "required": feat.attr("required"),
                "glEsVersion": feat.attr("glEsVersion"),
            }
        )
    queries = root.find("queries")
    if queries is not None:
        for child in queries.children:
            m.queries.append({"tag": child.tag, "attributes": {a.name: a.value for a in child.attributes}})

    app = root.find("application")
    if app is None:
        m.warnings.append("Manifest has no <application> element.")
        return m
    label_attr = app.attr_obj("label")
    icon_attr = app.attr_obj("icon")
    theme_attr = app.attr_obj("theme")
    m.application_label = _resolve(label_attr, table)
    m.application_icon = _resolve(icon_attr, table)
    m.application_theme = _resolve(theme_attr, table)
    m.debuggable = _bool_or_none(app.attr("debuggable")) or False
    m.allow_backup = _bool_or_none(app.attr("allowBackup"))
    m.uses_cleartext = _bool_or_none(app.attr("usesCleartextTraffic"))
    m.application_meta_data = _meta_data(app)

    for child in app.children:
        if child.tag not in COMPONENT_TAGS:
            continue
        name = child.attr("name", None) or ""
        comp = Component(
            kind=child.tag,
            name=name,
            exported=_bool_or_none(child.attr("exported")),
            enabled=_bool_or_none(child.attr("enabled")),
            permission=child.attr("permission"),
            process=child.attr("process"),
            launch_mode=child.attr("launchMode"),
            intent_filters=_intent_filters(child),
            meta_data=_meta_data(child),
            authorities=child.attr("authorities"),
            target_activity=child.attr("targetActivity"),
        )
        if comp.exported is None and comp.intent_filters:
            # Pre-API-31 default: a component with an intent filter is exported.
            comp.exported = True
        m.components.append(comp)
        for f in comp.intent_filters:
            actions = [a.lower() for a in f.get("actions", [])]
            cats = [c.lower() for c in f.get("categories", [])]
            if "android.intent.action.main" in actions and "android.intent.category.launcher" in cats:
                m.launcher_activities.append(name)
            for data in f.get("data", []):
                if data.get("scheme"):
                    m.deep_links.append(
                        {
                            "component": name,
                            "scheme": data.get("scheme"),
                            "host": data.get("host"),
                            "path": data.get("path") or data.get("pathPrefix") or data.get("pathPattern"),
                            "mimeType": data.get("mimeType"),
                        }
                    )
    return m


def _resolve(attr, table: ResourceTable | None) -> str | None:
    if attr is None:
        return None
    if table is not None and attr.value.startswith("@"):
        resolved = table.resolve_by_name(attr.value[1:])
        if resolved is not None:
            return resolved
    if attr.value.startswith("@ref/0x") and table is not None:
        try:
            res_id = int(attr.value[7:], 16)
        except ValueError:
            return attr.value
        name = table.resolve_name(res_id)
        value = table.resolve_value(res_id)
        if name and value is not None:
            return value
        if name:
            return f"@{name}"
        return attr.value
    return attr.value


def resolve_refs_in_document(doc: AxmlDocument, table: ResourceTable | None) -> None:
    """Rewrite ``@ref/0x7f...`` attribute values to ``@type/name``, in place."""
    if table is None or doc.root is None:
        return
    for node in doc.root.walk():
        for attr in node.attributes:
            if attr.value.startswith("@ref/0x"):
                try:
                    res_id = int(attr.value[7:], 16)
                except ValueError:
                    continue
                name = table.resolve_name(res_id)
                if name:
                    attr.value = f"@{name}"
