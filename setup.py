from setuptools import find_packages, setup

setup(
    name="erpnext-tally-integration",
    version="0.1.0",
    description="ERPNext v16 to TallyPrime 7.1 integration",
    packages=find_packages(),
    include_package_data=True,
    zip_safe=False,
)

