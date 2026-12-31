# ipfixprobe, the flow exporter used for the IoT-23 external test (docs/decision_log.md, D-17 and D-19).
#   docker build -t ipfixprobe docker/ipfixprobe
FROM almalinux:9
RUN dnf install -y dnf-plugins-core epel-release && \
    dnf copr enable -y @CESNET/ipfixprobe epel-9-$(uname -m) && \
    dnf install -y "ipfixprobe-5.8.0*" "ipfixprobe-input-pcap-5.8.0*"
