FROM registry.fedoraproject.org/fedora:45
RUN dnf -y install python3 rpm rpm-build rpm-sign createrepo_c gnupg2 libcap && dnf clean all
