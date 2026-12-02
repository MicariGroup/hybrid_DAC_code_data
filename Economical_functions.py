import numpy as np
from yaml import Loader
import yaml
import os
import math
import scipy.integrate


def Psat_H2O(T):  # T in [ºC], Ps in Pa
    Ps = 611.21 * np.exp((18.678 - T / 234.5) * T / (T + 273.15 - 16.01))
    return Ps

def av_heat_capacity_fluid(n_dict, Cp_fluid_dict):  # J/molK
    Cg = 0
    ntot=sum(n_dict.values())
    for key in n_dict.keys():
        Cg += n_dict[key]/ntot * Cp_fluid_dict[key]
    return Cg

def T_targ(T, *data):  # This function is used by fsolve in line #160 to calculate the saturation T
    P_heat, y_H2O = data
    return P_heat * 1e5 * y_H2O - Psat_H2O(T - 273)


def calculation_purchased_fan_cost(DP, vol_flow):  # from McQueen et al. 2020, DP in Pa, vol flow in m3/s -> power in W
    """
    Calculate the cost of a purchased fan based on pressure drop and volumetric flow rate.
    This function uses the formula from McQueen et al. 2020 to estimate the cost of a fan.
    Parameters:
    DP (float): Pressure drop across the fan in Pascals (Pa).
    vol_flow (float): Volumetric flow rate through the fan in cubic meters per second (m^3/s).
    Returns:
    float: Estimated cost of the fan.
    """
    if vol_flow == 0:
        cost = 0
    else:
        cost = np.exp(6.8929 + 0.79 * np.log(DP * vol_flow / 745.7))

    return cost

def calculation_purchased_fan_cost_energy_based(dP , vol_flow, Price_per_kw, efficinecy, N_train):  # from Marina's paper, dP in Pa, vol flow in m3/s
    power_required = dP * vol_flow / (efficinecy * 1000)  # in kW
    purchased_cost = power_required * N_train * Price_per_kw
    return purchased_cost

def calculation_fan_cost_Seader_Propeller_fan(vol_flow , param_config , N_contactor , N_column_per_train): # CEPCI = 567, average of 2013, vol_flow[cubic_foot/min]
    vol_flow_contactor = vol_flow * param_config['n_plates_per_contactor'] * 35.31467 * 60 # m3/s to ft3/min
    purchased_cost_per_contactor = np.exp(6.16328 - 0.28635*np.log(vol_flow_contactor) + 0.04866*(np.log(vol_flow_contactor)**2)) 
    purchased_cost = purchased_cost_per_contactor * N_contactor / N_column_per_train
    return purchased_cost

def calculation_cost_heat_exchanger(param_config, Vfeed_des, Tlow_in, Thot_in, A_HX):
    if A_HX == 0:
        cost_HX = 0
    else:
        cost_HX = 10 ** (4.1884 - 0.3030 * np.log10(A_HX) + 0.1634 * (np.log10(A_HX)) ** 2)
    return cost_HX


def calculation_cost_HX_shelltube(A):  # from Zanco et al 2021
    base_cost = np.exp(11.0545 - 0.9228 * np.log(A) + 0.09861 * (np.log(A)) ** 2)  # assuming Fm = Fp = 1
    return base_cost


def calculation_cost_HX_shelltube_turton_2001(A):  # from Turton (costs referred to 2001)
    base_cost = np.power(10, (4.1884 - 0.303 * np.log10(A) + 0.1634 * (np.log10(A)) ** 2))  # assuming Fm = Fp = 1
    return base_cost


def calculation_cost_vacuum_pump_Seader(param_config,
                                        flow_rate):  # flow_rate in m3/s    # Obtained from seader textbook (Table 16.32)
    S_ft3min = flow_rate * 35.315 * 60
    max_flow = 270  # ft3/min
    if S_ft3min > max_flow:
        N_VP = round(S_ft3min / max_flow) + 1
        purchased_cost = (9785 * max_flow ** 0.36) * N_VP
    else:
        purchased_cost = 9785 * S_ft3min ** 0.36  # coefficients for three-stage claw VP from Zanco et al.
    return purchased_cost

################### Improved economical part based on Marina's paper 
def calculation_switching_valve_cost(param_config, number_contactors):   ### This is direct cost which also includes installation cost 
    cost_switching_valve = param_config['direct_cost_per_valve'] * number_contactors
    return cost_switching_valve

def calculation_vacuum_pump_cost(param_config, power_cons_vacuum_pump, N_trains): # From Marina et al 
    vacuum_pump_cost = power_cons_vacuum_pump * N_trains * param_config['cost_per_kw_vacuum_pump'] 
    return vacuum_pump_cost

def calculation_heat_pump_cost(param_config , HP_capacity):  # Pieper et. al 2018, Cost based on Million Euro and HP_capacity based on MW
    ### for air-source heat pump: 
    total_investment_cost_heatpump_euro = 0.67744 * HP_capacity + 0.18831 
    total_investment_cost_heatpump_dollar = total_investment_cost_heatpump_euro / param_config['Euro_to_USD'] * 1e6 
    return total_investment_cost_heatpump_dollar

def Total_equipment_installed_cost_calculator(param_config, DP_fan_ads, DP_fan_des, inlet_vol_flow_ads,
                                                    inlet_vol_flow_des,
                                                    T_air, T_des, N_trains, N_contactors, time_des, time_ads,
                                                    cross_section, length, power_cons_vacuum_pump, A_HX, N_col_per_train):
    vacuum_pump_cost = calculation_vacuum_pump_cost(param_config, power_cons_vacuum_pump, N_trains) * param_config['CEPCI_2024'] / param_config['CEPCI_2014']
    vacuum_pump_cost_installed = vacuum_pump_cost * (1 + param_config['inst_factor_VP'])
    # vacuum_pump_cost = calculation_cost_vacuum_pump_Seader(param_config, inlet_vol_flow_des * N_trains)
    # fan_cost_ads = calculation_purchased_fan_cost(DP_fan_ads, inlet_vol_flow_ads * N_trains) * param_config['CEPCI_2024'] / param_config['CEPCI_2001'] ### Old equation
    ##fan_cost_ads = calculation_purchased_fan_cost_energy_based(DP_fan_ads, inlet_vol_flow_ads, param_config['cost_per_kw_fan'], param_config['efficiency_blower'], N_trains) * param_config['CEPCI_2024'] / param_config['CEPCI_2014']
    ##fan_cost_ads_installed = fan_cost_ads * (1 + param_config['inst_factor_fan'])
    fan_cost_ads_Seader = calculation_fan_cost_Seader_Propeller_fan(inlet_vol_flow_ads, param_config , N_contactors , N_col_per_train) * param_config['CEPCI_2024'] / param_config['CEPCI_2013']
    fan_cost_ads_Seader_installed = fan_cost_ads_Seader * (1 + param_config['inst_factor_fan'])
    # fan_cost_des = calculation_purchased_fan_cost(DP_fan_des, inlet_vol_flow_des * N_trains) * np.ceil(time_des / time_ads) * param_config['CEPCI_2024'] / param_config['CEPCI_2001'] ### old equation
    ##fan_cost_des = calculation_purchased_fan_cost_energy_based(DP_fan_des, inlet_vol_flow_des, param_config['cost_per_kw_fan'], param_config['efficiency_blower'], N_trains) * param_config['CEPCI_2024'] / param_config['CEPCI_2014']
    ##fan_cost_des_installed = fan_cost_des * (1 + param_config['inst_factor_fan'])
    fan_cost_des_Seader = calculation_fan_cost_Seader_Propeller_fan(inlet_vol_flow_des, param_config , N_contactors , N_col_per_train) * param_config['CEPCI_2024'] / param_config['CEPCI_2013']
    fan_cost_des_Seader_installed = fan_cost_des_Seader * (1 + param_config['inst_factor_fan'])
    HX_cost = calculation_cost_heat_exchanger(param_config, inlet_vol_flow_des * N_trains, T_air, T_des, A_HX) * np.ceil(time_des / time_ads) * param_config['CEPCI_2024'] / param_config['CEPCI_2001']
    HX_cost_installed = HX_cost * (1 + param_config['inst_factor_HX'])
    A_single_contactor = param_config['n_plates_per_contactor'] * (2 * cross_section)
    cost_single_contactor = calculation_cost_HX_shelltube_turton_2001(A_single_contactor) * param_config['CEPCI_2024'] / param_config['CEPCI_2001']
    cost_contactor_installed = cost_single_contactor * N_contactors * (1 + param_config['inst_factor_contactor'])
    cost_switching_valves_installed = calculation_switching_valve_cost(param_config, N_contactors)
    tot_cost_sorbent = cross_section * length * param_config['pho_bulk_packing'] * param_config['cost_sorbent'] * param_config['n_plates_per_contactor'] * N_contactors
    #tot_installed_cost = fan_cost_ads_installed + fan_cost_des_installed + HX_cost_installed \
    #                + cost_contactor_installed  + tot_cost_sorbent + vacuum_pump_cost_installed + cost_switching_valves_installed
    tot_installed_cost = fan_cost_ads_Seader_installed + fan_cost_des_Seader_installed + HX_cost_installed \
                    + cost_contactor_installed  + tot_cost_sorbent + vacuum_pump_cost_installed + cost_switching_valves_installed
                    

    #return tot_installed_cost, vacuum_pump_cost_installed, fan_cost_ads_installed, fan_cost_des_installed, HX_cost_installed, cost_contactor_installed, cost_switching_valves_installed,tot_cost_sorbent
    return tot_installed_cost, vacuum_pump_cost_installed, fan_cost_ads_Seader_installed, fan_cost_des_Seader_installed, HX_cost_installed, cost_contactor_installed, cost_switching_valves_installed,tot_cost_sorbent

def EPC_cost_calculator(Total_installed_equipment_cost, param_config): 
    indirect_cost = param_config['fraction_indirect_cost_EPC'] * Total_installed_equipment_cost
    EPC_cost = Total_installed_equipment_cost + indirect_cost
    return EPC_cost

def EPC_cost_calculator_with_heat_pump(Total_installed_equipment_cost, param_config, total_heat_cons_wc): 
    indirect_cost = param_config['fraction_indirect_cost_EPC'] * Total_installed_equipment_cost
    EPC_cost = Total_installed_equipment_cost + indirect_cost
    Heat_pump_EPC_cost = calculation_heat_pump_cost(param_config, total_heat_cons_wc/1000) ### Converting from kW to MW
    EPC_cost_with_heat_pump = EPC_cost + Heat_pump_EPC_cost
    return Heat_pump_EPC_cost, EPC_cost_with_heat_pump

def TPC_FOAK_calculator(EPC_cost, param_config):
    Process_contingency = param_config['fraction_process_contingency'] * EPC_cost
    Project_contingency = param_config['fraction_project_contingency'] * EPC_cost
    TPC_FOAK = EPC_cost + Process_contingency + Project_contingency
    return TPC_FOAK

def TCR_cost_calculator(TPC_FOAK, param_config): 
    Owners_cost = param_config['fraction_owners_cost'] * TPC_FOAK
    Interest_during_construction = param_config['fraction_interest_during_construction'] * TPC_FOAK
    TCR_cost = TPC_FOAK + Owners_cost + Interest_during_construction
    return TCR_cost

def TPC_NOAK_calculator(TCR_cost, param_config):
    learning_factor = param_config['learning_factor']
    b = -np.log(1 - learning_factor) / np.log(2)
    TPC_NOAK = TCR_cost * (param_config['Q_NOAK']/param_config['Q_FOAK']) ** -b
    return TPC_NOAK

def fixed_operating_cost_calculator(TPC_NOAK, param_config):
    fixed_cost = param_config['fraction_fixed_operating_cost'] * TPC_NOAK
    return fixed_cost

def calculation_water_cost(param_config, water_consumption, N_trains):
    water_cost = water_consumption * N_trains * param_config['cost_water'] * param_config['annual_operating_hours']
    return water_cost

def calculation_capital_charge_factor(param_config): 
    capital_charge_factor = (param_config['discount_rate'] * ((1 + param_config['discount_rate']) ** param_config['Plant_lifetime'])) / (((1 + param_config['discount_rate'])**param_config['Plant_lifetime']) - 1)
    return capital_charge_factor

def calculation_annualized_investment_cost(param_config, total_plant_cost):  # $/y
    annualized_investment_cost = (total_plant_cost * calculation_capital_charge_factor(param_config)) 
    return annualized_investment_cost

def calculation_sorbent_replacement(lifetime, packing_cost, packing_mass):  # $/y
    replacement_cost = packing_mass * packing_cost * 1 / lifetime
    return replacement_cost


def calculation_electricity_cost(spec_el_cost, total_electric_cons, hour_per_year):  # $/y
    electricity_cost = spec_el_cost * total_electric_cons * hour_per_year
    return electricity_cost


def calculation_thermal_energy_cost(spec_heat_cost, total_heat_cons, hour_per_year):  # $/y
    heat_cost = spec_heat_cost * total_heat_cons * hour_per_year
    return heat_cost


def calculation_maint_cost(maint_factor, total_plant_cost):  # $/y
    maintenance_cost = maint_factor * total_plant_cost
    return maintenance_cost


def gasliq_H2O_calc(n_dict, T, P):
    ntot = sum(n_dict.values())  # total molar flow rate
    y_H2O = n_dict['H2O'] / ntot  # H2O molar fraction
    y_H2O_eq = Psat_H2O(T - 273.15) / P  # maximum gaseous water molar fraction
    # print(y_H2O_eq,y_H2O)
    y_H2O_gas = np.minimum(y_H2O_eq, y_H2O)  # if yH2O>yH2O_eq the gaseous water molar fraction is set as the eq value
    n_cond = (n_dict['H2O']-y_H2O_gas*ntot) / (1-y_H2O_gas)
    n_H2O_gas = n_dict['H2O'] - n_cond  # calculate moles in gas phase
    n_H2O_liq = n_cond  # calculate moles in gas phase
    return n_H2O_gas, n_H2O_liq


def calculate_memb_energy(n_dict_out, Tl=303, P=1):
    n_H2O_gas, n_H2O_liq = gasliq_H2O_calc(n_dict_out, T=Tl, P=P*1e5)
    n_dict_out['H2O'] = n_H2O_gas
    n_tot_gas = sum(n_dict_out.values())
    x_CO2 = n_dict_out['CO2']/n_tot_gas
    memb_energy = 0.15929655*(x_CO2**(-0.79870615)) # formula from membranes
    return memb_energy

def calculate_xCO2_entrance(n_dict_out, Tl, P):
    #n_H2O_gas = gasliq_H2O_calc(n_dict_out, T=Tl, P=P*1e5)
    n_H2O_gas, n_H2O_liq = gasliq_H2O_calc(n_dict_out, T=Tl, P=P*1e5)
    n_dict_out['H2O'] = n_H2O_gas
    n_tot_gas = sum(n_dict_out.values())
    x_CO2 = n_dict_out['CO2']/n_tot_gas
    return x_CO2



def calculation_cost_HX_shelltube_turton_2001(A):  # from Turton (costs referred to 2001)
    base_cost = np.power(10, (4.1884 - 0.303 * np.log10(A) + 0.1634 * (np.log10(A)) ** 2))  # assuming Fm = Fp = 1
    return base_cost

def calculation_compressor_cost(inlet_flow, DP): #  DP in Pa, vol flow in m3/s
    # a = 121.412
    # b = 0.9
    # c = 1.032
    cost = np.exp(6.8929 + 0.79 * np.log(DP * inlet_flow / 745.7))
    return cost # a * (inlet_flow**b) * (c**pressure)

