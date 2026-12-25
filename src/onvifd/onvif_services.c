#include "onvifd.h"

/* ---- the parts of the answers ---- */

static void url_web(const char *path)
{
	P("%s://%s", G.web_proto, g_ip);
	if (G.web_port != 80) P(":%d", G.web_port);
	P("%s", path);
}

static void x_mc(void)
{
	PS("<tt:Multicast><tt:Address><tt:Type>IPv4</tt:Type><tt:IPv4Address>0.0.0.0</tt:IPv4Address></tt:Address><tt:Port>0</tt:Port><tt:TTL>0</tt:TTL><tt:AutoStart>false</tt:AutoStart></tt:Multicast>");
}

static const char *const kname[] = { "VideoSource", "VideoEncoder", "AudioSource", "AudioEncoder", "AudioOutput", "AudioDecoder" };

static int kcount(int k)
{
	switch (k) {
	case K_VSC: return 1;
	case K_VEC: return G.nst;
	case K_ASC: case K_AEC: return G.audio ? 1 : 0;
	default: return G.audio && G.talk ? 1 : 0;
	}
}

static void ktok(int k, int i, char *o, size_t n)
{
	if (k == K_VEC) snprintf(o, n, "VideoEncoderConfig_%d", i + 1);
	else snprintf(o, n, "%sConfig_1", kname[k]);
}

static const char *codec_name(int c) { return c == 2 ? "H265" : "H264"; }

/* inside of a configuration element */
static void kbody(int k, int i, int v2)
{
	char t[40];
	int uses = k == K_VEC ? 1 : G.nst;

	ktok(k, i, t, sizeof t);
	P("<tt:Name>%s</tt:Name><tt:UseCount>%d</tt:UseCount>", t, uses);
	switch (k) {
	case K_VSC:
		P("<tt:SourceToken>VideoSource_1</tt:SourceToken><tt:Bounds x=\"0\" y=\"0\" width=\"%d\" height=\"%d\"/>", G.mw, G.mh);
		break;
	case K_VEC: {
		const struct stream *s = &G.st[i];

		P("<tt:Encoding>%s</tt:Encoding><tt:Resolution><tt:Width>%d</tt:Width><tt:Height>%d</tt:Height></tt:Resolution>", codec_name(s->codec), s->w, s->h);
		if (v2) {
			P("<tt:RateControl ConstantBitRate=\"false\"><tt:FrameRateLimit>%d</tt:FrameRateLimit><tt:BitrateLimit>%d</tt:BitrateLimit></tt:RateControl>", s->fps, s->kbps);
			x_mc();
			PS("<tt:Quality>5</tt:Quality>");
		} else {
			P("<tt:Quality>5</tt:Quality><tt:RateControl><tt:FrameRateLimit>%d</tt:FrameRateLimit><tt:EncodingInterval>1</tt:EncodingInterval><tt:BitrateLimit>%d</tt:BitrateLimit></tt:RateControl>", s->fps, s->kbps);
			if (s->codec != 2) P("<tt:H264><tt:GovLength>%d</tt:GovLength><tt:H264Profile>Main</tt:H264Profile></tt:H264>", s->gop);
			x_mc();
			PS("<tt:SessionTimeout>PT60S</tt:SessionTimeout>");
		}
		break;
	}
	case K_ASC:
		PS("<tt:SourceToken>AudioSource_1</tt:SourceToken>");
		break;
	case K_AEC:
		if (v2) { PS("<tt:Encoding>PCMA</tt:Encoding>"); x_mc(); PS("<tt:Bitrate>64</tt:Bitrate><tt:SampleRate>8</tt:SampleRate>"); }
		else { PS("<tt:Encoding>G711</tt:Encoding><tt:Bitrate>64</tt:Bitrate><tt:SampleRate>8</tt:SampleRate>"); x_mc(); PS("<tt:SessionTimeout>PT60S</tt:SessionTimeout>"); }
		break;
	case K_AOC:
		PS("<tt:OutputToken>AudioOutput_1</tt:OutputToken><tt:SendPrimacy>www.onvif.org/ver20/HalfDuplex/Auto</tt:SendPrimacy><tt:OutputLevel>100</tt:OutputLevel>");
		break;
	default:
		break;
	}
}

/* <tag token=...[ media2 attributes]> */
static void kopen(const char *tag, int k, int i, int v2)
{
	char t[40];

	ktok(k, i, t, sizeof t);
	P("<%s token=\"%s\"", tag, t);
	if (v2 && k == K_VEC) P(" GovLength=\"%d\" Profile=\"Main\"", G.st[i].gop);
	PS(">");
}

static void kemit(const char *tag, int k, int i, int v2)
{
	kopen(tag, k, i, v2);
	kbody(k, i, v2);
	P("</%s>", tag);
}

static void profile_name(int i, char *o, size_t n) { snprintf(o, n, "profile_%d", i + 1); }

static void profile1(const char *tag, int i)
{
	char t[24];

	profile_name(i, t, sizeof t);
	P("<%s token=\"%s\" fixed=\"true\"><tt:Name>%s</tt:Name>", tag, t, G.st[i].name);
	kemit("tt:VideoSourceConfiguration", K_VSC, 0, 0);
	if (kcount(K_ASC)) kemit("tt:AudioSourceConfiguration", K_ASC, 0, 0);
	kemit("tt:VideoEncoderConfiguration", K_VEC, i, 0);
	if (kcount(K_AEC)) kemit("tt:AudioEncoderConfiguration", K_AEC, 0, 0);
	if (kcount(K_AOC)) {
		PS("<tt:Extension>");
		kemit("tt:AudioOutputConfiguration", K_AOC, 0, 0);
		kemit("tt:AudioDecoderConfiguration", K_ADC, 0, 0);
		PS("</tt:Extension>");
	}
	P("</%s>", tag);
}

static void profile2(const char *tag, int i)
{
	char t[24];

	profile_name(i, t, sizeof t);
	P("<%s token=\"%s\" fixed=\"true\"><tr2:Name>%s</tr2:Name><tr2:Configurations>", tag, t, G.st[i].name);
	kemit("tr2:VideoSource", K_VSC, 0, 1);
	if (kcount(K_ASC)) kemit("tr2:AudioSource", K_ASC, 0, 1);
	kemit("tr2:VideoEncoder", K_VEC, i, 1);
	if (kcount(K_AEC)) kemit("tr2:AudioEncoder", K_AEC, 0, 1);
	if (kcount(K_AOC)) {
		kemit("tr2:AudioOutput", K_AOC, 0, 1);
		kemit("tr2:AudioDecoder", K_ADC, 0, 1);
	}
	P("</tr2:Configurations></%s>", tag);
}

void scopes_text(char sep_is_space)
{
	const char *base = "onvif://www.onvif.org/";
	static const char *const fixed[] = { "Profile/Streaming", "Profile/T", "type/video_encoder", "type/audio_encoder", "type/NetworkVideoTransmitter" };
	int first = 1;

	for (int i = 0; i < 5; i++) {
		if (!first) PS(sep_is_space ? " " : "|");
		first = 0;
		P("%s%s", base, fixed[i]);
	}
	P(" %shardware/", base); scope_enc(G.hw);
	P(" %sname/", base); scope_enc(G.dname);
	P(" %slocation/", base); scope_enc(G.loc);
}

static void x_scopes_soap(void)
{
	static const char *const fixed[] = { "Profile/Streaming", "Profile/T", "type/video_encoder", "type/audio_encoder", "type/NetworkVideoTransmitter" };

	for (int i = 0; i < 5; i++)
		P("<tds:Scopes><tt:ScopeDef>Fixed</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/%s</tt:ScopeItem></tds:Scopes>", fixed[i]);
	PS("<tds:Scopes><tt:ScopeDef>Configurable</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/hardware/"); scope_enc(G.hw); PS("</tt:ScopeItem></tds:Scopes>");
	PS("<tds:Scopes><tt:ScopeDef>Configurable</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/name/"); scope_enc(G.dname); PS("</tt:ScopeItem></tds:Scopes>");
	PS("<tds:Scopes><tt:ScopeDef>Configurable</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/location/"); scope_enc(G.loc); PS("</tt:ScopeItem></tds:Scopes>");
}

static void xaddr(const char *svc) { P("http://%s:%d/onvif/%s", g_ip, G.port, svc); }

/* capability roots of the three services */
static void cap_device(void)
{
	PS("<tds:Capabilities><tds:Network IPFilter=\"false\" ZeroConfiguration=\"false\" IPVersion6=\"false\" DynDNS=\"false\" Dot11Configuration=\"false\" HostnameFromDHCP=\"false\" NTP=\"0\"/>"
	   "<tds:Security UsernameToken=\"true\" HttpDigest=\"false\" RELToken=\"false\"/>"
	   "<tds:System DiscoveryResolve=\"true\" DiscoveryBye=\"true\" RemoteDiscovery=\"false\" SystemBackup=\"false\" SystemLogging=\"false\" FirmwareUpgrade=\"false\"/></tds:Capabilities>");
}

static void cap_media(void)
{
	P("<trt:Capabilities SnapshotUri=\"true\" Rotation=\"false\" VideoSourceMode=\"false\" OSD=\"false\"><trt:ProfileCapabilities MaximumNumberOfProfiles=\"%d\"/>"
	  "<trt:StreamingCapabilities RTPMulticast=\"false\" RTP_TCP=\"true\" RTP_RTSP_TCP=\"true\"/></trt:Capabilities>", G.nst);
}

static void cap_media2(void)
{
	P("<tr2:Capabilities SnapshotUri=\"true\" Rotation=\"false\" VideoSourceMode=\"false\" OSD=\"false\" TemporaryOSDText=\"false\" Mask=\"false\">"
	  "<tr2:ProfileCapabilities MaximumNumberOfProfiles=\"%d\" ConfigurationsSupported=\"VideoSource VideoEncoder%s\"/>"
	  "<tr2:StreamingCapabilities RTSPStreaming=\"true\" RTPMulticast=\"false\" RTP_RTSP_TCP=\"true\"/></tr2:Capabilities>",
	  G.nst, G.audio ? (G.talk ? " AudioSource AudioEncoder AudioOutput AudioDecoder" : " AudioSource AudioEncoder") : "");
}

/* ---- the services ---- */

static int stream_of_token(const char *b, const char *end, int *idx)
{
	char t[48];

	*idx = 0;
	if (!get_text(b, end, "ProfileToken", t, sizeof t) || !t[0]) return 1;
	for (int i = 0; i < G.nst; i++) {
		char p[24];

		profile_name(i, p, sizeof p);
		if (!strcmp(t, p)) { *idx = i; return 1; }
	}
	return 0;
}

static int no_profile(void) { return fault(1, "ter:InvalidArgs", "ter:NoProfile", "The requested profile token does not exist"); }

static int op_datetime(void)
{
	time_t t = time(NULL);
	struct tm u, l;

	gmtime_r(&t, &u);
	localtime_r(&t, &l);
	P("<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:DateTimeType>%s</tt:DateTimeType><tt:DaylightSavings>%s</tt:DaylightSavings>",
	  "NTP", l.tm_isdst > 0 ? "true" : "false");
	PS("<tt:TimeZone><tt:TZ>"); PX(G.tz); PS("</tt:TZ></tt:TimeZone>");
	P("<tt:UTCDateTime><tt:Time><tt:Hour>%d</tt:Hour><tt:Minute>%d</tt:Minute><tt:Second>%d</tt:Second></tt:Time><tt:Date><tt:Year>%d</tt:Year><tt:Month>%d</tt:Month><tt:Day>%d</tt:Day></tt:Date></tt:UTCDateTime>",
	  u.tm_hour, u.tm_min, u.tm_sec, u.tm_year + 1900, u.tm_mon + 1, u.tm_mday);
	P("<tt:LocalDateTime><tt:Time><tt:Hour>%d</tt:Hour><tt:Minute>%d</tt:Minute><tt:Second>%d</tt:Second></tt:Time><tt:Date><tt:Year>%d</tt:Year><tt:Month>%d</tt:Month><tt:Day>%d</tt:Day></tt:Date></tt:LocalDateTime>",
	  l.tm_hour, l.tm_min, l.tm_sec, l.tm_year + 1900, l.tm_mon + 1, l.tm_mday);
	PS("</tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>");
	return 200;
}

int op_device(const char *act, const char *b, const char *end)
{
	if (!strcmp(act, "GetSystemDateAndTime")) return op_datetime();
	if (!strcmp(act, "GetDeviceInformation")) {
		PS("<tds:GetDeviceInformationResponse>");
		PXe("tds:Manufacturer", G.vendor); PXe("tds:Model", G.model); PXe("tds:FirmwareVersion", G.fw);
		PXe("tds:SerialNumber", G.serial); PXe("tds:HardwareId", G.hw);
		PS("</tds:GetDeviceInformationResponse>");
		return 200;
	}
	if (!strcmp(act, "GetCapabilities")) {
		PS("<tds:GetCapabilitiesResponse><tds:Capabilities><tt:Device><tt:XAddr>"); xaddr("device_service");
		PS("</tt:XAddr><tt:Network><tt:IPFilter>false</tt:IPFilter><tt:ZeroConfiguration>false</tt:ZeroConfiguration><tt:IPVersion6>false</tt:IPVersion6><tt:DynDNS>false</tt:DynDNS></tt:Network>"
		   "<tt:System><tt:DiscoveryResolve>true</tt:DiscoveryResolve><tt:DiscoveryBye>true</tt:DiscoveryBye><tt:RemoteDiscovery>false</tt:RemoteDiscovery><tt:SystemBackup>false</tt:SystemBackup>"
		   "<tt:SystemLogging>false</tt:SystemLogging><tt:FirmwareUpgrade>false</tt:FirmwareUpgrade><tt:SupportedVersions><tt:Major>2</tt:Major><tt:Minor>5</tt:Minor></tt:SupportedVersions></tt:System>"
		   "<tt:Security><tt:TLS1.1>false</tt:TLS1.1><tt:TLS1.2>false</tt:TLS1.2><tt:OnboardKeyGeneration>false</tt:OnboardKeyGeneration><tt:AccessPolicyConfig>false</tt:AccessPolicyConfig><tt:X.509Token>false</tt:X.509Token><tt:SAMLToken>false</tt:SAMLToken><tt:KerberosToken>false</tt:KerberosToken><tt:RELToken>false</tt:RELToken></tt:Security>"
		   "</tt:Device><tt:Events><tt:XAddr>"); xaddr("event_service");
		PS("</tt:XAddr><tt:WSSubscriptionPolicySupport>true</tt:WSSubscriptionPolicySupport><tt:WSPullPointSupport>true</tt:WSPullPointSupport><tt:WSPausableSubscriptionManagerInterfaceSupport>false</tt:WSPausableSubscriptionManagerInterfaceSupport></tt:Events><tt:Media><tt:XAddr>"); xaddr("media_service");
		PS("</tt:XAddr><tt:StreamingCapabilities><tt:RTPMulticast>false</tt:RTPMulticast><tt:RTP_TCP>true</tt:RTP_TCP><tt:RTP_RTSP_TCP>true</tt:RTP_RTSP_TCP></tt:StreamingCapabilities></tt:Media>"
		   "</tds:Capabilities></tds:GetCapabilitiesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetServices")) {
		char v[16];
		int cap = get_text(b, end, "IncludeCapability", v, sizeof v) && (!strcmp(v, "true") || !strcmp(v, "1"));

		PS("<tds:GetServicesResponse><tds:Service><tds:Namespace>http://www.onvif.org/ver10/device/wsdl</tds:Namespace><tds:XAddr>"); xaddr("device_service");
		PS("</tds:XAddr>"); if (cap) { PS("<tds:Capabilities>"); cap_device(); PS("</tds:Capabilities>"); }
		PS("<tds:Version><tt:Major>2</tt:Major><tt:Minor>5</tt:Minor></tds:Version></tds:Service>");
		PS("<tds:Service><tds:Namespace>http://www.onvif.org/ver10/media/wsdl</tds:Namespace><tds:XAddr>"); xaddr("media_service");
		PS("</tds:XAddr>"); if (cap) { PS("<tds:Capabilities>"); cap_media(); PS("</tds:Capabilities>"); }
		PS("<tds:Version><tt:Major>2</tt:Major><tt:Minor>6</tt:Minor></tds:Version></tds:Service>");
		PS("<tds:Service><tds:Namespace>http://www.onvif.org/ver20/media/wsdl</tds:Namespace><tds:XAddr>"); xaddr("media2_service");
		PS("</tds:XAddr>"); if (cap) { PS("<tds:Capabilities>"); cap_media2(); PS("</tds:Capabilities>"); }
		PS("<tds:Version><tt:Major>2</tt:Major><tt:Minor>0</tt:Minor></tds:Version></tds:Service>");
		PS("<tds:Service><tds:Namespace>http://www.onvif.org/ver10/events/wsdl</tds:Namespace><tds:XAddr>"); xaddr("event_service");
		PS("</tds:XAddr>"); if (cap) { PS("<tds:Capabilities>"); cap_events(); PS("</tds:Capabilities>"); }
		PS("<tds:Version><tt:Major>2</tt:Major><tt:Minor>6</tt:Minor></tds:Version></tds:Service></tds:GetServicesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetServiceCapabilities")) {
		PS("<tds:GetServiceCapabilitiesResponse>"); cap_device(); PS("</tds:GetServiceCapabilitiesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetScopes")) {
		PS("<tds:GetScopesResponse>"); x_scopes_soap(); PS("</tds:GetScopesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetHostname")) {
		char h[64];

		if (gethostname(h, sizeof h - 1)) scpy(h, sizeof h, "camera");
		h[sizeof h - 1] = 0;
		PS("<tds:GetHostnameResponse><tds:HostnameInformation><tt:FromDHCP>false</tt:FromDHCP>"); PXe("tt:Name", h);
		PS("</tds:HostnameInformation></tds:GetHostnameResponse>");
		return 200;
	}
	if (!strcmp(act, "GetNetworkInterfaces")) {
		char ip[48];

		scpy(ip, sizeof ip, g_ip);
		iface_ip(ip, sizeof ip);
		PS("<tds:GetNetworkInterfacesResponse><tds:NetworkInterfaces token=\""); PX(p_iface);
		PS("\"><tt:Enabled>true</tt:Enabled><tt:Info><tt:Name>"); PX(p_iface);
		P("</tt:Name><tt:HwAddress>%s</tt:HwAddress><tt:MTU>1500</tt:MTU></tt:Info>", G.mac);
		P("<tt:IPv4><tt:Enabled>true</tt:Enabled><tt:Config><tt:Manual><tt:Address>%s</tt:Address><tt:PrefixLength>%d</tt:PrefixLength></tt:Manual><tt:DHCP>false</tt:DHCP></tt:Config></tt:IPv4>", ip, iface_prefix());
		PS("</tds:NetworkInterfaces></tds:GetNetworkInterfacesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetDNS")) {
		PS("<tds:GetDNSResponse><tds:DNSInformation><tt:FromDHCP>true</tt:FromDHCP></tds:DNSInformation></tds:GetDNSResponse>");
		return 200;
	}
	if (!strcmp(act, "GetNTP")) {
		PS("<tds:GetNTPResponse><tds:NTPInformation><tt:FromDHCP>false</tt:FromDHCP></tds:NTPInformation></tds:GetNTPResponse>");
		return 200;
	}
	if (!strcmp(act, "GetUsers")) { PS("<tds:GetUsersResponse/>"); return 200; }
	if (!strcmp(act, "GetDiscoveryMode")) {
		PS("<tds:GetDiscoveryModeResponse><tds:DiscoveryMode>Discoverable</tds:DiscoveryMode></tds:GetDiscoveryModeResponse>");
		return 200;
	}
	if (!strcmp(act, "GetWsdlUrl")) {
		PS("<tds:GetWsdlUrlResponse><tds:WsdlUrl>http://www.onvif.org/Documents/Specifications.aspx</tds:WsdlUrl></tds:GetWsdlUrlResponse>");
		return 200;
	}
	return 0;
}

/* Get[Compatible]<Kind>Configuration[s] of Media (ver10): returns 0 when the name is not of that shape */
static int op_media_cfg(const char *act, const char *b, const char *end)
{
	const char *p = act;
	int compat = 0, k = -1, plural = 0;
	size_t l;

	if (strncmp(p, "Get", 3)) return 0;
	p += 3;
	if (!strncmp(p, "Compatible", 10)) { compat = 1; p += 10; }
	for (int i = 0; i < 6; i++) {
		l = strlen(kname[i]);
		if (!strncmp(p, kname[i], l) && !strncmp(p + l, "Configuration", 13)) { k = i; p += l + 13; break; }
	}
	if (k < 0) return 0;
	if (*p == 's' && !p[1]) plural = 1;
	else if (*p || compat) return 0;
	{
		char tok[48], t[40];
		int have = plural ? 0 : get_text(b, end, "ConfigurationToken", tok, sizeof tok);
		int cnt = kcount(k), done = 0;

		P("<trt:Get%s%sConfiguration%sResponse>", compat ? "Compatible" : "", kname[k], plural ? "s" : "");
		for (int i = 0; i < cnt; i++) {
			ktok(k, i, t, sizeof t);
			if (have && strcmp(tok, t)) continue;
			kemit(plural ? "trt:Configurations" : "trt:Configuration", k, i, 0);
			done++;
		}
		if (!plural && (!done)) return fault(1, "ter:InvalidArgs", "ter:NoConfig", "The configuration token does not exist");
		P("</trt:Get%s%sConfiguration%sResponse>", compat ? "Compatible" : "", kname[k], plural ? "s" : "");
	}
	return 200;
}

int op_media(const char *act, const char *b, const char *end)
{
	int i, r;

	if (!strcmp(act, "GetServiceCapabilities")) { PS("<trt:GetServiceCapabilitiesResponse>"); cap_media(); PS("</trt:GetServiceCapabilitiesResponse>"); return 200; }
	if (!strcmp(act, "GetProfiles")) {
		PS("<trt:GetProfilesResponse>");
		for (i = 0; i < G.nst; i++) profile1("trt:Profiles", i);
		PS("</trt:GetProfilesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetProfile")) {
		char t[48];

		if (!get_text(b, end, "ProfileToken", t, sizeof t) || !stream_of_token(b, end, &i)) return no_profile();
		PS("<trt:GetProfileResponse>"); profile1("trt:Profile", i); PS("</trt:GetProfileResponse>");
		return 200;
	}
	if (!strcmp(act, "GetStreamUri") || !strcmp(act, "GetSnapshotUri")) {
		int snap = act[3] == 'S' && act[4] == 'n';

		if (!stream_of_token(b, end, &i)) return no_profile();
		P("<trt:Get%sUriResponse><trt:MediaUri><tt:Uri>", snap ? "Snapshot" : "Stream");
		if (snap) url_web("/cgi-bin/currentpic.cgi"); else P("rtsp://%s:%d/%s", g_ip, G.rtsp_port, G.st[i].rp);
		P("</tt:Uri><tt:InvalidAfterConnect>false</tt:InvalidAfterConnect><tt:InvalidAfterReboot>false</tt:InvalidAfterReboot><tt:Timeout>PT0S</tt:Timeout></trt:MediaUri></trt:Get%sUriResponse>", snap ? "Snapshot" : "Stream");
		return 200;
	}
	if (!strcmp(act, "GetVideoSources")) {
		P("<trt:GetVideoSourcesResponse><trt:VideoSources token=\"VideoSource_1\"><tt:Framerate>%d</tt:Framerate><tt:Resolution><tt:Width>%d</tt:Width><tt:Height>%d</tt:Height></tt:Resolution></trt:VideoSources></trt:GetVideoSourcesResponse>",
		  G.st[0].fps, G.mw, G.mh);
		return 200;
	}
	if (!strcmp(act, "GetAudioSources")) {
		PS("<trt:GetAudioSourcesResponse>");
		if (G.audio) PS("<trt:AudioSources token=\"AudioSource_1\"><tt:Channels>1</tt:Channels></trt:AudioSources>");
		PS("</trt:GetAudioSourcesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetAudioOutputs")) {
		PS("<trt:GetAudioOutputsResponse>");
		if (kcount(K_AOC)) PS("<trt:AudioOutputs token=\"AudioOutput_1\"/>");
		PS("</trt:GetAudioOutputsResponse>");
		return 200;
	}
	if (!strcmp(act, "GetGuaranteedNumberOfVideoEncoderInstances")) {
		P("<trt:GetGuaranteedNumberOfVideoEncoderInstancesResponse><trt:TotalNumber>%d</trt:TotalNumber><trt:H264>%d</trt:H264></trt:GetGuaranteedNumberOfVideoEncoderInstancesResponse>", G.nst, G.nst);
		return 200;
	}
	r = op_media_cfg(act, b, end);
	if (r) return r;
	if (!strncmp(act, "Set", 3) || !strncmp(act, "Add", 3) || !strncmp(act, "Remove", 6))
		return fault(0, "ter:Action", "ter:ConfigModify", "The configuration is read-only");
	return 0;
}

int op_media2(const char *act, const char *b, const char *end)
{
	const char *p = act;
	int i, k = -1;
	size_t l;

	if (!strcmp(act, "GetServiceCapabilities")) { PS("<tr2:GetServiceCapabilitiesResponse>"); cap_media2(); PS("</tr2:GetServiceCapabilitiesResponse>"); return 200; }
	if (!strcmp(act, "GetProfiles")) {
		char t[48];
		int only = get_text(b, end, "Token", t, sizeof t) && t[0], n = 0;

		PS("<tr2:GetProfilesResponse>");
		for (i = 0; i < G.nst; i++) {
			char pn[24];

			profile_name(i, pn, sizeof pn);
			if (only && strcmp(pn, t)) continue;
			profile2("tr2:Profiles", i);
			n++;
		}
		if (only && !n) return no_profile();
		PS("</tr2:GetProfilesResponse>");
		return 200;
	}
	if (!strcmp(act, "GetStreamUri") || !strcmp(act, "GetSnapshotUri")) {
		int snap = act[3] == 'S' && act[4] == 'n';

		if (!stream_of_token(b, end, &i)) return no_profile();
		P("<tr2:Get%sUriResponse><tr2:Uri>", snap ? "Snapshot" : "Stream");
		if (snap) url_web("/cgi-bin/currentpic.cgi"); else P("rtsp://%s:%d/%s", g_ip, G.rtsp_port, G.st[i].rp);
		P("</tr2:Uri></tr2:Get%sUriResponse>", snap ? "Snapshot" : "Stream");
		return 200;
	}
	if (strncmp(p, "Get", 3) == 0) {
		p += 3;
		for (i = 0; i < 6; i++) {
			l = strlen(kname[i]);
			if (!strncmp(p, kname[i], l) && !strcmp(p + l, "Configurations")) { k = i; break; }
		}
	}
	if (k >= 0) {
		char tok[48], t[40];
		int have = get_text(b, end, "ConfigurationToken", tok, sizeof tok) && tok[0];

		P("<tr2:Get%sConfigurationsResponse>", kname[k]);
		for (i = 0; i < kcount(k); i++) {
			ktok(k, i, t, sizeof t);
			if (have && strcmp(tok, t)) continue;
			kemit("tr2:Configurations", k, i, 1);
		}
		P("</tr2:Get%sConfigurationsResponse>", kname[k]);
		return 200;
	}
	if (!strncmp(act, "Set", 3) || !strncmp(act, "Create", 6) || !strncmp(act, "Delete", 6) || !strncmp(act, "Add", 3) || !strncmp(act, "Remove", 6))
		return fault(0, "ter:Action", "ter:ConfigModify", "The configuration is read-only");
	return 0;
}
