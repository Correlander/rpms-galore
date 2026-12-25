FROM registry.fedoraproject.org/fedora:45@sha256:eb6cfbd441875644bd3f8df8e43347a667753268b42e856441b271c4c2748e43
RUN dnf -y install python3 rpm rpm-build rpm-sign createrepo_c gnupg2 libcap && dnf clean all
